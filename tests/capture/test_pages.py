"""Blocked pages, cookie banners, PNG files, broken captures."""

import base64
import io
import os
import shutil
import tempfile
import unittest
from unittest import mock

from PIL import Image as PILImage

import time

from cuttings.capture import blocking, cookie_banners, page_shots


# ---------- shared helpers ----------
class TestBlockedPages(unittest.TestCase):

    def test_bot_check(self):
        self.assertEqual(blocking.blocked_reason('Just a moment...', ''), 'the site showed a bot check')

    def test_not_found_wording(self):
        # Reuters' wording, missed by the first version
        self.assertEqual(blocking.blocked_reason("We can't find that page", 'Go home'), 'the page was not found')

    def test_access_denied(self):
        self.assertEqual(blocking.blocked_reason('Access Denied', ''), 'the site denied access')

    def test_long_article_mentioning_captcha_is_not_blocked(self):
        article = 'A long article about how CAPTCHA tests work. ' * 100
        self.assertIsNone(blocking.blocked_reason('How CAPTCHAs work', article))

    def test_headline_about_access_is_not_blocked(self):
        article = 'Paragraph of a normal article. ' * 100
        self.assertIsNone(blocking.blocked_reason('Access denied to new users, says regulator', article))

    def test_block_page_titles_with_site_names(self):
        long_text = 'x ' * 2000  # a long page: only the title can tell
        self.assertEqual(blocking.blocked_reason('Attention Required! | Cloudflare', long_text), 'the site showed a bot check')
        self.assertEqual(blocking.blocked_reason('Page not found - Reuters', long_text), 'the page was not found')
        self.assertEqual(blocking.blocked_reason('403 Forbidden', long_text), 'the site denied access')

    def test_short_block_page_without_a_telling_title(self):
        self.assertEqual(blocking.blocked_reason('reuters.com', 'Verify you are human by completing the action below.'),
                         'the site showed a bot check')

    def test_http_status(self):
        self.assertEqual(blocking.status_reason(404), 'the page was not found (HTTP 404)')
        self.assertEqual(blocking.status_reason(403), 'the site denied access (HTTP 403)')
        self.assertEqual(blocking.status_reason(429), 'the site is rate limiting (HTTP 429)')
        self.assertEqual(blocking.status_reason(503), 'the site had an error (HTTP 503)')
        self.assertIsNone(blocking.status_reason(200))
        self.assertIsNone(blocking.status_reason(0))  # status not reported

    def test_page_blocked_reason_uses_status_first(self):
        browser = mock.Mock(title='Some page')
        browser.execute_script.side_effect = [404]
        self.assertEqual(blocking.page_blocked_reason(browser), 'the page was not found (HTTP 404)')


class TestCookieBanner(unittest.TestCase):

    def setUp(self):
        patcher = mock.patch.object(time, 'sleep')
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_banner_on_the_page(self):
        browser = mock.Mock()
        browser.execute_script.return_value = '#onetrust-accept-btn-handler'
        self.assertEqual(cookie_banners.accept_cookie_banner(browser), '#onetrust-accept-btn-handler')
        browser.find_elements.assert_not_called()

    def test_banner_in_a_consent_iframe(self):
        frame = mock.Mock()
        frame.get_attribute.side_effect = lambda name: {'id': 'sp_message_iframe_1', 'src': '', 'title': ''}[name]
        other = mock.Mock()
        other.get_attribute.side_effect = lambda name: {'id': 'ad-frame', 'src': 'https://ads.example', 'title': ''}[name]
        browser = mock.Mock()
        browser.find_elements.return_value = [other, frame]
        browser.execute_script.side_effect = [None, 'Accept all']
        self.assertEqual(cookie_banners.accept_cookie_banner(browser), 'Accept all')
        browser.switch_to.frame.assert_called_once_with(frame)  # the ad frame is not entered
        browser.switch_to.default_content.assert_called_once_with()

    def test_no_banner(self):
        browser = mock.Mock()
        browser.execute_script.return_value = None
        browser.find_elements.return_value = []
        self.assertIsNone(cookie_banners.accept_cookie_banner(browser))


class TestSavePng(unittest.TestCase):

    def test_written_complete_with_no_part_file(self):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp)
        browser = mock.Mock()
        browser.execute_cdp_cmd.return_value = {'data': base64.b64encode(b'\x89PNG').decode('ascii')}
        path = os.path.join(tmp, 'shot.png')
        page_shots.save_png(browser, path, {'x': 0, 'y': 10, 'width': 600, 'height': 700})
        self.assertEqual(os.listdir(tmp), ['shot.png'])
        params = browser.execute_cdp_cmd.call_args[0][1]
        self.assertEqual(params['clip'], {'x': 0, 'y': 10, 'width': 600, 'height': 700, 'scale': 1})
        self.assertTrue(params['captureBeyondViewport'])


class FakePageBrowser(object):
    """A loaded page: the post (selector) may or may not be on it."""

    def __init__(self, post_clip=None, title='Post', login_overlay=False, status=200):
        self.post_clip = post_clip
        self.title = title
        self.login_overlay = login_overlay
        self.status = status
        self.saved_clip = None

    def set_page_load_timeout(self, seconds):
        pass

    def get(self, url):
        pass

    def set_script_timeout(self, seconds):
        pass

    def execute_async_script(self, script, *args):
        pass

    def execute_script(self, script, *args):
        if 'responseStatus' in script:
            return self.status
        if 'document.body.innerText' in script:
            return 'page text'
        if 'input[type="password"]' in script:
            return self.login_overlay
        if 'getBoundingClientRect' in script and 'pad' in script:
            return dict(self.post_clip) if self.post_clip else None
        if 'complete' in script:
            return 0
        return None

    def execute_cdp_cmd(self, command, params):
        if command == 'Page.getLayoutMetrics':
            return {'cssContentSize': {'width': 1000, 'height': 3000}, 'cssLayoutViewport': {'clientHeight': 900}}
        if command == 'Emulation.setDeviceMetricsOverride':
            self.viewports = getattr(self, 'viewports', []) + [params['height']]
            return {}
        self.saved_clip = params['clip']
        self.beyond = params.get('captureBeyondViewport')
        # a real PNG of the captured size (times its scale), with something drawn on it, as Chrome returns
        out = io.BytesIO()
        size = (int(params['clip']['width'] * params['clip']['scale']), int(params['clip']['height'] * params['clip']['scale']))
        picture = PILImage.new('RGB', size, 'white')
        for y in range(0, size[1], 40):
            picture.paste((20, 20, 20), (10, y, size[0] - 10, y + 12))
        picture.save(out, 'PNG')
        return {'data': base64.b64encode(out.getvalue()).decode('ascii')}


class TestBrokenCaptures(unittest.TestCase):

    def picture(self, draw):
        path = os.path.join(tempfile.mkdtemp(), 'shot.png')
        self.addCleanup(shutil.rmtree, os.path.dirname(path))
        image = PILImage.new('RGB', (2560, 4000), 'white')
        draw(image)
        image.save(path)
        return path

    def test_narrow_strip_and_blank_pages_are_spotted(self):
        # Craigslist after "capture beyond the viewport": its content squeezed into the left 160 px
        strip = self.picture(lambda im: [im.paste((40, 40, 200), (0, y, 300, y + 20)) for y in range(0, 600, 40)])
        self.assertIn('narrow strip', page_shots.broken_capture_reason(strip))
        blank = self.picture(lambda im: im.paste((30, 30, 30), (0, 0, 2560, 300)))       # a header, then nothing
        self.assertIn('of the capture is blank', page_shots.broken_capture_reason(blank, page_text_length=5000))
        page = self.picture(lambda im: [im.paste((30, 30, 30), (100, y, 2400, y + 16)) for y in range(0, 4000, 50)])
        self.assertIsNone(page_shots.broken_capture_reason(page))
        self.assertEqual(page_shots.broken_capture_reason(self.picture(lambda im: None)), 'the capture is blank')

    def test_whole_page_is_captured_with_a_fitted_viewport(self):
        browser = FakePageBrowser()
        path = os.path.join(tempfile.mkdtemp(), 'page.png')
        self.addCleanup(shutil.rmtree, os.path.dirname(path))
        with mock.patch.object(time, 'sleep'):
            height, full = page_shots.capture_whole_page(browser, path, 1000, 20000)
        self.assertEqual((height, full), (3000, 3000))
        self.assertEqual(browser.viewports, [3000, 900])  # as tall as the page, then back
        self.assertFalse(browser.beyond)                  # nothing resized during the capture
