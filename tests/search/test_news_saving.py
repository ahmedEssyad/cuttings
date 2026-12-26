"""Deep news searches and saving articles."""

import unittest
from unittest import mock

import time

from cuttings.capture import blocking, cookie_banners
from cuttings.search.news import cli, client


# ---------- news: --deep ----------
class TestDeepSearch(unittest.TestCase):

    def result(self, source, title):
        return {'title': title, 'source': source, 'age': '1 day ago', 'snippet': '',
                'google_link': 'https://www.google.com/goto?url=' + source + title}

    def test_every_search_runs_and_results_take_turns(self):
        news = client.NewsSearch()
        per_search = [
            [self.result('CNBC', 'A'), self.result('BBC', 'B'), self.result('CNN', 'C')],
            [self.result('cnbc', 'a!'), self.result('Reuters', 'D')],   # same story as CNBC/A
            [self.result('AP', 'E')], [self.result('FT', 'F')], [], [self.result('NYT', 'G')],
        ]
        calls = []

        def search_pages(url, limit, arguments, browser, max_pages):
            calls.append(url)
            return per_search[len(calls) - 1]

        arguments = dict((name, None) for name in cli.args_list)
        arguments.update(deep=True, silent_mode=True)
        with mock.patch.object(news, 'search_pages', side_effect=search_pages), \
                mock.patch.object(news, 'resolve_link', side_effect=lambda link, proxy: link.replace(
                    'https://www.google.com/goto?url=', 'https://news.example/')):
            results = news.search('nvidia', 100, arguments, mock.Mock())
        self.assertEqual(len(calls), len(client.DEEP_SEARCHES))  # did not stop after the first search
        self.assertIn('tbs=qdr:y', calls[-1])
        self.assertEqual([r['title'] for r in results], ['A', 'D', 'E', 'F', 'G', 'B', 'C'])
        self.assertTrue(all(r['resolved'] for r in results))

    def test_deep_with_a_time_range_keeps_it(self):
        news = client.NewsSearch()
        arguments = dict((name, None) for name in cli.args_list)
        arguments.update(deep=True, silent_mode=True, time='past-7-days')
        with mock.patch.object(news, 'search_pages', return_value=[]) as search_pages:
            news.search('nvidia', 10, arguments, mock.Mock())
        urls = [c[0][0] for c in search_pages.call_args_list]
        self.assertEqual(len(urls), 2)
        self.assertTrue(all('qdr:w' in url for url in urls))


# ---------- news: blocked pages and crash recovery ----------
class TestSaveArticle(unittest.TestCase):

    def setUp(self):
        self.news = client.NewsSearch()
        self.news.browser = mock.Mock()
        self.arguments = dict((name, None) for name in cli.args_list)
        self.result = {'link': 'https://www.reuters.com/story', 'source': 'Reuters', 'title': 'Story'}

    def test_blocked_page_is_not_saved(self):
        with mock.patch.object(self.news, 'open_article', return_value=self.result['link']), \
                mock.patch.object(blocking, 'page_blocked_reason', return_value='the page was not found (HTTP 404)'), \
                mock.patch.object(self.news, 'capture_page') as capture:
            status, message = self.news.save_article(self.result, '/tmp/x.png', set(), self.arguments)
        self.assertEqual(status, 'blocked')
        self.assertIn('HTTP 404', message)
        capture.assert_not_called()

    def test_chrome_crash_restarts_and_retries(self):
        crash = Exception('invalid session id: session deleted because of page crash')
        new_browser = mock.Mock()
        with mock.patch.object(self.news, 'open_article', side_effect=[crash, self.result['link']]), \
                mock.patch.object(blocking, 'page_blocked_reason', return_value=None), \
                mock.patch.object(self.news, 'capture_page', return_value=('success', 'Saved')), \
                mock.patch.object(self.news, 'start_browser', return_value=new_browser) as start_browser:
            status, message = self.news.save_article(self.result, '/tmp/x.png', set(), self.arguments)
        self.assertEqual(status, 'saved')
        start_browser.assert_called_once_with(self.arguments)
        self.assertIs(self.news.browser, new_browser)

    def test_other_errors_are_not_retried(self):
        with mock.patch.object(self.news, 'open_article', side_effect=Exception('net::ERR_NAME_NOT_RESOLVED')), \
                mock.patch.object(self.news, 'start_browser') as start_browser:
            status, message = self.news.save_article(self.result, '/tmp/x.png', set(), self.arguments)
        self.assertEqual(status, 'failed')
        start_browser.assert_not_called()

    def test_accept_cookies_option(self):
        self.arguments['accept_cookies'] = True
        with mock.patch.object(self.news, 'open_article', return_value=self.result['link']), \
                mock.patch.object(cookie_banners, 'accept_cookie_banner', return_value='Accept all') as accept, \
                mock.patch.object(blocking, 'page_blocked_reason', return_value=None), \
                mock.patch.object(time, 'sleep'), \
                mock.patch.object(self.news, 'capture_page', return_value=('success', 'Saved')):
            self.news.save_article(self.result, '/tmp/x.png', set(), self.arguments)
        accept.assert_called_once_with(self.news.browser)
