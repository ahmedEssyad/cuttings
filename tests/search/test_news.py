"""Offline tests for NewsSearch (Google News search + full-page screenshots)."""

import base64
import json
import os
import shutil
import tempfile
import unittest
from unittest import mock

from cuttings.search import google_links
from cuttings.search.news import cli, client

try:
    from urllib.error import HTTPError
except ImportError:  # Python 2
    from urllib2 import HTTPError


class TestSearchUrl(unittest.TestCase):

    def setUp(self):
        self.news = client.NewsSearch()

    def test_plain_search_uses_news_tab(self):
        self.assertEqual(self.news.build_search_url('nvidia'), 'https://www.google.com/search?q=nvidia&tbm=nws')

    def test_time_and_sort(self):
        url = self.news.build_search_url('nvidia', time_filter='past-24-hours', sort_by_date=True)
        self.assertTrue(url.endswith('&tbs=qdr:d,sbd:1'))

    def test_safe_search(self):
        self.assertTrue(self.news.build_search_url('nvidia', safe_search=True).endswith('&tbm=nws&safe=active'))


class TestParseResults(unittest.TestCase):

    def test_rows_from_results_page(self):
        # lines as read from live results pages
        rows = [{'link': 'https://www.google.com/goto?url=a', 'title': 'Nvidia needs to retool corporate governance',
                 'lines': ['CNBC', 'Nvidia needs to retool corporate governance', 'Tom Hulick reflects.', '.',
                           '3 hours ago']},
                {'link': 'https://www.google.com/goto?url=b', 'title': 'Market reaction to Huang\'s return',
                 'lines': ['YouTube', '· FRANCE 24 English', 'Market reaction to Huang\'s return',
                           'Tech shares rebounded.', '.', '1 day ago']},
                {'link': 'https://www.google.com/goto?url=c', 'title': 'Older story',
                 'lines': ['Reuters', 'Older story', 'Snippet.', 'Nov 11, 2026']}]
        results = client.NewsSearch().parse_results(rows)
        self.assertEqual(results[0], {'title': 'Nvidia needs to retool corporate governance', 'source': 'CNBC',
                                      'age': '3 hours ago', 'snippet': 'Tom Hulick reflects.',
                                      'google_link': 'https://www.google.com/goto?url=a', 'published': '', 'picture': ''})
        self.assertEqual((results[1]['source'], results[1]['snippet'], results[1]['age']),
                         ('YouTube', 'Tech shares rebounded.', '1 day ago'))
        self.assertEqual(results[2]['age'], 'Nov 11, 2026')


class TestLinks(unittest.TestCase):

    def setUp(self):
        self.news = client.NewsSearch()

    def open_raising(self, error):
        opener = mock.Mock()
        opener.open.side_effect = error
        return mock.patch.object(google_links, 'build_opener', return_value=opener)

    def test_redirect_gives_real_address(self):
        error = HTTPError('https://www.google.com/goto?url=a', 302, 'Found',
                          {'Location': 'https://www.reuters.com/story'}, None)
        with self.open_raising(error):
            self.assertEqual(self.news.resolve_link('https://www.google.com/goto?url=a'),
                             'https://www.reuters.com/story')

    def test_waiting_page_keeps_google_link(self):
        opener = mock.Mock()  # Google answers 200 with a page that redirects using JavaScript
        with mock.patch.object(google_links, 'build_opener', return_value=opener):
            self.assertEqual(self.news.resolve_link('https://www.google.com/goto?url=a'),
                             'https://www.google.com/goto?url=a')

    def test_is_google_link(self):
        self.assertTrue(self.news.is_google_link('https://www.google.com/goto?url=a'))
        self.assertTrue(self.news.is_google_link('https://news.google.co.uk/x'))
        self.assertFalse(self.news.is_google_link('https://www.reuters.com/story'))
        self.assertFalse(self.news.is_google_link('https://blog.google/products/'))

    def test_file_name(self):
        name = self.news.file_name(4, {'source': 'Reuters', 'title': 'EXCLUSIVE: A/B "test" ' + 'x' * 300})
        self.assertTrue(name.startswith('4.Reuters - EXCLUSIVE_ A_B _test_ '))
        self.assertTrue(name.endswith('.png'))
        self.assertLessEqual(len(name.encode('utf-8')), 150)


class FakeCaptureBrowser(object):
    def __init__(self, page_height, viewport_height=900):
        self.page_height = page_height
        self.viewport_height = viewport_height

    def set_script_timeout(self, seconds):
        pass

    def execute_async_script(self, script, *args):
        return None

    def execute_cdp_cmd(self, command, params):
        if command == 'Page.getLayoutMetrics':
            return {'cssContentSize': {'width': 1280, 'height': self.page_height},
                    'cssLayoutViewport': {'clientHeight': self.viewport_height}}
        self.clip = params['clip']
        return {'data': base64.b64encode(b'\x89PNG fake').decode('ascii')}


class TestCapturePage(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp)
        self.path = os.path.join(self.tmp, '1.Reuters - Story.png')

    def test_full_page_is_saved(self):
        browser = FakeCaptureBrowser(page_height=7055)
        status, message = client.NewsSearch().capture_page(browser, self.path)
        self.assertEqual(status, 'success')
        self.assertIn('[1280x7055]', message)
        self.assertEqual(browser.clip['height'], 7055)
        with open(self.path, 'rb') as f:
            self.assertEqual(f.read(), b'\x89PNG fake')
        self.assertEqual(os.listdir(self.tmp), ['1.Reuters - Story.png'])  # no .part left

    def test_long_page_is_cut(self):
        browser = FakeCaptureBrowser(page_height=50000)
        status, message = client.NewsSearch().capture_page(browser, self.path, max_height=20000)
        self.assertEqual(browser.clip['height'], 20000)
        self.assertIn('cut at 20000 px', message)

    def test_one_screen_page_warns_about_login_wall(self):
        status, message = client.NewsSearch().capture_page(FakeCaptureBrowser(page_height=900), self.path)
        self.assertEqual(status, 'success')
        self.assertIn('login wall', message)


class TestSaveFlow(unittest.TestCase):

    RESULTS = [{'title': 'One', 'source': 'CNBC', 'age': '3 hours ago', 'snippet': 's',
                'google_link': 'https://www.google.com/goto?url=1', 'link': 'https://www.cnbc.com/one'},
               {'title': 'Two', 'source': 'Reuters', 'age': '1 week ago', 'snippet': 's',
                'google_link': 'https://www.google.com/goto?url=2', 'link': 'https://www.google.com/goto?url=2'}]

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp)
        self.news = client.NewsSearch()
        self.browser = mock.Mock()
        for name, value in [('start_browser', self.browser)]:
            patcher = mock.patch.object(self.news.images, name, return_value=value)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.landing = {'https://www.cnbc.com/one': 'https://www.cnbc.com/one',
                        'https://www.google.com/goto?url=2': 'https://www.reuters.com/two'}

    def run_search(self, **extra):
        arguments = {'keywords': 'nvidia', 'limit': 2, 'output_directory': self.tmp, 'silent_mode': True}
        arguments.update(extra)
        with mock.patch.object(self.news, 'search', side_effect=lambda *a: [dict(r) for r in self.RESULTS]), \
                mock.patch.object(self.news, 'open_article', side_effect=lambda b, url, t: self.landing[url]), \
                mock.patch.object(self.news, 'capture_page', side_effect=self.fake_capture) as capture:
            paths, errors = self.news.download(arguments)
        return paths, errors, capture

    def fake_capture(self, browser, path, max_height):
        open(path, 'wb').close()
        return 'success', 'Saved Screenshot ====> ' + os.path.basename(path)

    def folder_files(self):
        return sorted(f for f in os.listdir(os.path.join(self.tmp, 'nvidia')) if f.endswith('.png'))

    def index(self):
        with open(os.path.join(self.tmp, 'nvidia', 'news.json')) as f:
            return json.load(f)

    def test_saves_screenshots_with_real_addresses(self):
        paths, errors, capture = self.run_search()
        self.assertEqual(errors, 0)
        self.assertEqual(self.folder_files(), ['1.CNBC - One.png', '2.Reuters - Two.png'])
        # the Google link of the second article was resolved on the way to it
        self.assertEqual([e['link'] for e in self.index()], ['https://www.cnbc.com/one', 'https://www.reuters.com/two'])
        self.browser.quit.assert_called_once_with()

    def test_rerun_skips_saved_articles_even_when_found_only_after_arrival(self):
        self.run_search()
        paths, errors, capture = self.run_search()
        capture.assert_not_called()
        self.assertEqual(paths, {'nvidia': []})
        self.assertEqual(len(self.index()), 2)  # news.json not duplicated

    def test_links_only_takes_no_screenshots(self):
        paths, errors, capture = self.run_search(links_only=True)
        capture.assert_not_called()
        self.assertEqual(len(self.index()), 2)

    def test_one_browser_for_several_keywords(self):
        self.run_search(keywords='nvidia, amd', links_only=True)
        self.assertEqual(self.news.images.start_browser.call_count, 1)


class TestExitCode(unittest.TestCase):

    def test_nothing_saved_exits_with_3(self):
        with mock.patch.object(cli, 'user_input', return_value={'silent_mode': True, 'links_only': False}), \
                mock.patch.object(client.NewsSearch, 'download', return_value=({'nvidia': []}, 0)):
            with self.assertRaises(SystemExit) as raised:
                cli.main()
        self.assertEqual(raised.exception.code, 3)


if __name__ == '__main__':
    unittest.main()
