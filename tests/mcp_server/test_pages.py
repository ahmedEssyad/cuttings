"""read_article, screenshot, view and the article status."""

import io
import os
import shutil
import tempfile
import unittest
from unittest import mock

import pytest

from PIL import Image as PILImage

from mcp.server.mcpserver import Image
from mcp.server.mcpserver.exceptions import ToolError

import time as _time

pytest.importorskip('mcp')
pytest.importorskip('PIL')

from cuttings.capture import blocking, cookie_banners, page_shots  # noqa: E402
from cuttings.capture.posts import client as posts_client  # noqa: E402
from cuttings.mcp_server import browsing, imaging, links, page_dates  # noqa: E402
from cuttings.mcp_server.tools import pages, search as tools_search  # noqa: E402
from cuttings.search.news import client  # noqa: E402
from tests import support  # noqa: E402


class TestNewsAndArticles(support.SessionTest):

    def news_results(self):
        return [{'title': 'Story one', 'source': 'Reuters', 'age': '1 hour ago', 'snippet': 'Snippet.',
                 'google_link': 'https://www.google.com/goto?url=1', 'link': 'https://www.reuters.com/one'},
                {'title': 'Story two', 'source': 'CNBC', 'age': '2 days ago', 'snippet': 'Snippet.',
                 'google_link': 'https://www.google.com/goto?url=2', 'link': 'https://www.google.com/goto?url=2'}]

    def test_search_news_gives_ids(self):
        job = mock.Mock(id='job-1', ids=['news-2'])
        with mock.patch.object(self.session, 'get_browser', return_value=mock.Mock()), \
                mock.patch.object(links, 'look_up_links', return_value=job) as look_up, \
                mock.patch.object(client.NewsSearch, 'search', return_value=self.news_results()):
            text = tools_search.search_news('nvidia', limit=2)
        self.assertIn('news-1  Reuters | 1 hour ago | Story one', text)
        self.assertIn('https://www.reuters.com/one', text)
        self.assertIn('(address being looked up: job-1)', text)  # not the long Google link
        self.assertIn("job_status('job-1') lists them", text)
        self.assertEqual([r['id'] for r in look_up.call_args[0][0]], ['news-1', 'news-2'])
        self.assertEqual(self.session.results['news-2']['source'], 'CNBC')

    def read(self, text, part=1, blocked=None):
        self.session.results['news-1'] = {'id': 'news-1', 'type': 'news', 'link': 'https://www.google.com/goto?url=1'}
        browser = mock.Mock(page_source='<html></html>', title='Page title', current_url='https://www.reuters.com/one')
        self.session.browser = browser
        document = mock.Mock(text=text, title='Headline', author='A. Writer', date='2026-11-24', sitename='Reuters')
        with mock.patch.object(browsing, 'open_page', return_value='https://www.reuters.com/one'), \
                mock.patch.object(blocking, 'page_blocked_reason', return_value=blocked), \
                mock.patch.object(blocking, 'login_overlay_shown', return_value=False), \
                mock.patch.object(page_dates, 'stated', return_value='2026-11-24'), \
                mock.patch('trafilatura.bare_extraction', return_value=document):
            return pages.read_article('news-1', part)

    def test_article_text_with_its_details(self):
        text = self.read('First paragraph of the story.\nSecond paragraph.')
        self.assertTrue(text.startswith('Title: Headline\nSite: Reuters\nAuthor: A. Writer\nDate: 2026-11-24\n'
                                        'URL: https://www.reuters.com/one\nStatus: ok\nWords: 7'))
        self.assertIn('Second paragraph.', text)
        # the Google link was replaced by the article's address
        self.assertEqual(self.session.results['news-1']['link'], 'https://www.reuters.com/one')

    def test_long_article_in_parts(self):
        paragraph = 'word ' * 500  # about 2500 characters
        long_text = '\n'.join([paragraph] * 12)  # about 30000 characters -> 3 parts
        first = self.read(long_text, 1)
        self.assertIn('(part 1 of 3 - call again with part=2 for more)', first)
        last = pages.read_article('news-1', 3)  # from the cache, no second page load
        self.assertIn('(part 3 of 3)', last)

    def test_blocked_article(self):
        with self.assertRaises(ToolError) as raised:
            self.read('text', blocked='the page was not found (HTTP 404)')
        self.assertIn('HTTP 404', str(raised.exception))

    def test_a_page_a_picture_search_listed_is_read_not_its_picture(self):
        page = 'https://museum.example/ship'
        self.session.results['img-1'] = {'id': 'img-1', 'type': 'image', 'url': 'https://museum.example/ship.jpg', 'page': page}
        with mock.patch.object(browsing, 'open_page', side_effect=ToolError('stop here')) as opened:
            with self.assertRaises(ToolError):
                pages.read_article('img-1')
        self.assertEqual(opened.call_args_list[0].args[0], page)

    def test_unknown_id(self):
        with self.assertRaises(ToolError):
            pages.read_article('news-99')


class TestScreenshotsAndView(support.SessionTest):

    def test_screenshot_in_parts_captured_once(self):
        folder = os.path.join(self.tmp, 'test', 'screenshots')
        os.makedirs(folder)
        saved = support.png_file(os.path.join(folder, '1.reuters.com - Story.png'), 1280, 4652)
        browser = mock.Mock(current_url='https://www.reuters.com/one')
        with mock.patch.object(self.session, 'get_browser', return_value=browser), \
                mock.patch.object(posts_client.PageCapture, 'capture',
                                  return_value=('saved', 'Saved Page ====> 1.reuters.com - Story.png [1280x4652]', saved)) as capture:
            self.session.browser = browser
            first = pages.screenshot('https://www.reuters.com/one', scale=1)
            second = pages.screenshot('https://www.reuters.com/one', part=2, scale=1)
        self.assertEqual(capture.call_count, 1)  # part 2 comes from the saved file
        self.assertIn('Part 1 of 3 - call again with part=2', first[0])
        self.assertIsInstance(first[1], Image)
        self.assertEqual(support.jpeg_size(first[1])[0], 'JPEG')
        self.assertIn('Part 2 of 3', second[0])
        self.assertEqual(self.manifest()[0]['type'], 'screenshot')

    def test_login_wall_is_an_error_for_claude(self):
        browser = mock.Mock(current_url='https://www.facebook.com/NVIDIA')
        with mock.patch.object(self.session, 'get_browser', return_value=browser), \
                mock.patch.object(posts_client.PageCapture, 'capture',
                                  return_value=('login_required', 'Not saved: a login prompt covers the page', None)):
            self.session.browser = browser
            with self.assertRaises(ToolError) as raised:
                pages.screenshot('https://www.facebook.com/NVIDIA', mode='post')
        self.assertIn('login prompt', str(raised.exception))

    def test_bad_mode(self):
        with self.assertRaises(ToolError):
            pages.screenshot('https://x.com', mode='video')

    def test_view(self):
        path = support.png_file(os.path.join(self.tmp, 'a.png'), 2000, 1000)
        text, image = pages.view(path)
        self.assertIn('2000x1000', text)
        self.assertEqual(support.jpeg_size(image), ('JPEG', (1000, 500)))
        with self.assertRaises(ToolError):
            pages.view(os.path.join(self.tmp, 'missing.png'))


# ------------------------------------------------------------------ wrong output is never reported as success
class TestArticleStatus(unittest.TestCase):

    def test_statuses(self):
        headline = 'Anthropic shares jump on first day of trading after record IPO'
        story = ('Anthropic shares jumped on their first day of trading after the record IPO priced on Wednesday. '
                 'The company raised more money than expected. ' * 20)
        self.assertEqual(browsing.article_status(headline, story)[0], 'ok')
        paywall = 'Anthropic shares jump. Subscribe to unlock this article. Try unlimited access for $1.'
        self.assertEqual(browsing.article_status(headline, paywall)[0], 'paywall')
        consent = ('Cookie Notice. We and our partners use cookies and process personal data for advertising and '
                   'tracking. Manage your privacy preferences and consent. ' * 5)
        self.assertEqual(browsing.article_status(headline, consent)[0], 'consent')
        other = 'The weather in Lisbon will be sunny for the rest of the week with light winds. ' * 10
        self.assertEqual(browsing.article_status(headline, other)[0], 'suspect')
        # the page shows a subscription prompt and the text is short: maybe only the beginning
        self.assertEqual(browsing.article_status(headline, story[:1500], page_paywall=True)[0], 'partial')
        self.assertEqual(browsing.article_status(headline, story * 3, page_paywall=True)[0], 'ok')
        # NYT's wordings
        for wording in ('Enjoy unlimited access to all of The Times. See subscription options',
                        'Subscribe to The Times to read as many articles as you like',
                        'Create your free account or log in to continue reading'):
            self.assertTrue(blocking.paywall_reason(wording), wording)
        # a long article that mentions subscribing at the end is still the article
        self.assertEqual(browsing.article_status(headline, story * 3 + ' Subscribe to continue reading.')[0], 'ok')


class TestReadArticleStatus(support.SessionTest):

    def read(self, documents, clicked='Reject all', page_text=''):
        self.session.results['news-1'] = {'id': 'news-1', 'type': 'news', 'link': 'https://www.cnbc.com/one',
                                          'title': 'Anthropic shares jump on first day of trading'}
        self.session.browser = mock.Mock(page_source='<html></html>', title='T', current_url='https://www.cnbc.com/one')
        self.session.browser.execute_script.return_value = page_text  # what the page shows
        with mock.patch.object(browsing, 'open_page', return_value='https://www.cnbc.com/one'), \
                mock.patch.object(blocking, 'page_blocked_reason', return_value=None), \
                mock.patch.object(blocking, 'login_overlay_shown', return_value=False), \
                mock.patch.object(cookie_banners, 'handle_cookie_banner', return_value=clicked) as banner, \
                mock.patch.object(_time, 'sleep'), \
                mock.patch('trafilatura.bare_extraction', side_effect=[
                    mock.Mock(text=text, title='T', author='', date='', sitename='CNBC') for text in documents]):
            return pages.read_article('news-1'), banner

    consent = ('Cookie Notice. We and our partners use cookies and process personal data for advertising and '
               'tracking. Manage your privacy preferences and consent. ' * 5)
    story = 'Anthropic shares jump on the first day of trading, after the IPO. ' * 30

    def test_consent_notice_is_rejected_and_the_page_read_again(self):
        text, banner = self.read([self.consent, self.story])
        banner.assert_called_once_with(self.session.browser, 'reject')
        self.assertIn('Status: ok', text)
        self.assertIn('Anthropic shares jump', text)

    def test_consent_notice_that_stays_gives_no_body(self):
        text, banner = self.read([self.consent], clicked=None)
        self.assertIn('Status: consent', text)
        self.assertIn('The article text is not available', text)
        self.assertNotIn('Cookie Notice', text)
        self.assertNotIn('news-1', self.session.articles)  # not cached

    def test_sign_in_gate_gives_no_body(self):
        # the Guardian: the page shows the first paragraph and a gate; the full text is in the page source
        gate = 'Enjoy reading free journalism from around the world? Sign in now.'
        text, _ = self.read([self.story], page_text='First paragraph.\n' + gate)
        self.assertIn('Status: signin-gate - the page shows a sign-in gate', text)
        self.assertIn('The article text is not available. The user can sign in (a free account)', text)
        self.assertNotIn('Anthropic shares jump on the first day', text)

    def test_gate_lines_inside_an_article_are_removed(self):
        text, _ = self.read([self.story + '\nSign in to keep reading\n' + self.story])
        self.assertIn('Status: ok', text)
        self.assertNotIn('Sign in to keep reading', text)

    def test_paywall_gives_no_body(self):
        text, banner = self.read(['Anthropic shares jump. Subscribe to unlock this article.'])
        self.assertIn('Status: paywall', text)
        self.assertIn('browser(action="show")', text)


class TestCookiesAndPaywalls(unittest.TestCase):

    def test_reject_is_the_default(self):
        browser = mock.Mock()
        browser.execute_script.return_value = '#onetrust-reject-all-handler'
        self.assertEqual(cookie_banners.handle_cookie_banner(browser), '#onetrust-reject-all-handler')
        selectors, words = browser.execute_script.call_args[0][1:]
        self.assertIn('#onetrust-reject-all-handler', selectors)
        self.assertNotIn('#onetrust-accept-btn-handler', selectors)
        self.assertIn('reject', words)
        self.assertIsNone(cookie_banners.handle_cookie_banner(browser, 'nonsense'))

    def test_detectors(self):
        screenshots = blocking
        self.assertTrue(screenshots.paywall_reason('Subscribe to unlock this article'))
        self.assertTrue(screenshots.paywall_reason('Try unlimited access. Already a subscriber? Sign in'))
        self.assertIsNone(screenshots.paywall_reason('Shares jumped by 17% on Thursday.'))
        self.assertTrue(screenshots.is_consent_text('We and our partners use cookies, personal data and tracking for advertising'))
        self.assertFalse(screenshots.is_consent_text('Anthropic shares jumped on their first day of trading.'))
        self.assertEqual(screenshots.blocked_reason('', 'Please confirm that you are human to continue'),
                         'the site showed a bot check')


# ------------------------------------------------------------------ captures at 2x and page metadata
class TestSharperCaptures(unittest.TestCase):

    def test_scale_is_passed_to_chrome_and_long_pages_stay_within_the_pixel_limit(self):
        browser = mock.Mock()
        out = io.BytesIO()
        PILImage.new('RGB', (4, 4)).save(out, 'PNG')
        browser.execute_cdp_cmd.return_value = {'data': __import__('base64').b64encode(out.getvalue()).decode()}
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp)
        page_shots.save_png(browser, os.path.join(tmp, 'a.png'), {'x': 0, 'y': 0, 'width': 600, 'height': 200}, 2)
        self.assertEqual(browser.execute_cdp_cmd.call_args[0][1]['clip']['scale'], 2.0)
        page_shots.save_png(browser, os.path.join(tmp, 'b.png'), {'x': 0, 'y': 0, 'width': 1280, 'height': 20000}, 2)
        clip = browser.execute_cdp_cmd.call_args[0][1]['clip']
        self.assertLessEqual(clip['width'] * clip['height'] * 4, page_shots.MAX_CAPTURE_PIXELS)
        page_shots.save_png(browser, os.path.join(tmp, 'c.png'), {'x': 0, 'y': 0, 'width': 10, 'height': 10}, 99)
        self.assertEqual(browser.execute_cdp_cmd.call_args[0][1]['clip']['scale'], 3.0)  # at most 3

    def test_parts_cover_the_same_page_length_at_any_scale(self):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp)
        at_1 = support.png_file(os.path.join(tmp, '1x.png'), 1280, 4800)
        at_2 = support.png_file(os.path.join(tmp, '2x.png'), 2560, 9600)
        self.assertEqual(imaging.parts(at_1, 1)[2], imaging.parts(at_2, 1, scale=2)[2])
