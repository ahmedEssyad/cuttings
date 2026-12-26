"""Hidden, visible and auto browser modes."""

import os
import unittest
from unittest import mock

import pytest

from mcp.server.mcpserver.exceptions import ToolError

pytest.importorskip('mcp')
pytest.importorskip('PIL')

from cuttings.capture import page_shots  # noqa: E402
from cuttings.capture.posts import client as posts_client  # noqa: E402
from cuttings.mcp_server import failures, sessions  # noqa: E402
from cuttings.mcp_server.tools import browser as tools_browser, pages, search as tools_search  # noqa: E402
from cuttings.search.images import client as images_client  # noqa: E402
from cuttings.search.videos import client as videos_client  # noqa: E402
from tests import support  # noqa: E402


class ModeTest(support.SessionTest):

    def setUp(self):
        support.SessionTest.setUp(self)
        self.saved_mode = (self.session.mode, set(self.session.visible_sites), self.session.pinned_visible,
                           self.session.browser_visible)
        self.session.mode, self.session.pinned_visible, self.session.browser_visible = 'auto', False, False
        self.session.visible_sites = set()
        self.started = []

        def start_browser(chromedriver, show, *args, **kwargs):
            chrome = support.FakeChrome(show)
            self.started.append(chrome)
            return chrome

        for target, name, value in [(self.session.images, 'start_browser', start_browser),
                                    (page_shots, 'set_screenshot_size', lambda *a: None),
                                    (self.session, 'pace_google', lambda: None)]:
            patcher = mock.patch.object(target, name, side_effect=value) if name != 'pace_google' \
                else mock.patch.object(target, name, new=value)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.addCleanup(self.restore_mode)

    def restore_mode(self):
        (self.session.mode, self.session.visible_sites, self.session.pinned_visible,
         self.session.browser_visible) = self.saved_mode


class TestModeSettings(unittest.TestCase):

    def mode(self, **env):
        with mock.patch.dict(os.environ, env, clear=False):
            for name in ('CUTTINGS_BROWSER', 'CUTTINGS_SHOW_BROWSER'):
                if name not in env:
                    os.environ.pop(name, None)
            return sessions.Session().mode

    def test_modes(self):
        self.assertEqual(self.mode(), 'auto')
        self.assertEqual(self.mode(CUTTINGS_BROWSER='visible'), 'visible')
        self.assertEqual(self.mode(CUTTINGS_BROWSER='HIDDEN'), 'hidden')
        self.assertEqual(self.mode(CUTTINGS_SHOW_BROWSER='1'), 'visible')  # earlier versions
        self.assertEqual(self.mode(CUTTINGS_SHOW_BROWSER='0'), 'hidden')
        self.assertEqual(self.mode(CUTTINGS_BROWSER='nonsense'), 'auto')

    def test_sites(self):
        self.assertEqual(failures.site('https://m.facebook.com/x'), 'facebook.com')
        self.assertEqual(failures.site('https://www.google.com/search?q=x'), 'google.com')
        self.assertEqual(failures.site('https://news.bbc.co.uk/a'), 'bbc.co.uk')


class TestAutoMode(ModeTest):

    def test_hidden_by_default_and_switching_keeps_one_chrome(self):
        browser = self.session.get_browser('https://www.reuters.com/a')
        self.assertFalse(browser.visible)
        self.assertIs(self.session.get_browser('https://www.reuters.com/b'), browser)  # no restart
        self.session.visible_sites.add('x.com')
        visible = self.session.get_browser('https://x.com/nvidia/status/1')
        self.assertTrue(visible.visible)
        self.assertTrue(browser.quit_called)  # the hidden one was closed first

    def test_captcha_opens_the_window_once_and_google_stays_there(self):
        answers = iter([False, True])  # hidden: CAPTCHA; window: the user solved it
        with mock.patch.object(self.session.images, 'open_search_page', side_effect=lambda *a: next(answers)):
            self.session.open_google('https://www.google.com/search?q=x')
        self.assertEqual([c.visible for c in self.started], [False, True])
        self.assertIn('google.com', self.session.visible_sites)

    def test_captcha_still_there_asks_the_user(self):
        with mock.patch.object(self.session.images, 'open_search_page', return_value=False):
            with self.assertRaises(ToolError) as raised:
                self.session.open_google('https://www.google.com/search?q=x')
        self.assertIn('The Chrome window is open in front', str(raised.exception))
        self.assertEqual(len(self.started), 2)  # one switch, not a loop

    def test_video_search_captcha_retried_in_the_window(self):
        calls = []

        def search(query, limit, arguments, browser):
            calls.append(arguments['show_browser'])
            if not browser.visible:
                browser.page_source = '<form id="captcha-form">'
                return []
            return [{'title': 'T', 'url': 'https://www.youtube.com/shorts/abc', 'site': 'YouTube', 'duration': '0:30'}]

        with mock.patch.object(videos_client.VideoSearch, 'search', side_effect=search), \
                mock.patch.object(self.session.images, 'open_url', side_effect=OSError('no network in tests')):
            content = tools_search.search_videos('nvidia', short=True)
        self.assertEqual(calls, [False, True])
        self.assertIn('1 videos', content[0])

    def screenshot_with(self, outcomes):
        """capture() answers per attempt; returns the result of the screenshot tool."""
        folder = os.path.join(self.tmp, 'test', 'screenshots')
        os.makedirs(folder, exist_ok=True)
        answers = iter(outcomes)

        def capture(tool, url, folder, number, arguments):
            status, message, size = next(answers)
            path = support.png_file(os.path.join(folder, '%d.shot.png' % number), *size) if size else None
            return status, message, path

        with mock.patch.object(posts_client.PageCapture, 'capture', autospec=True, side_effect=capture), \
                mock.patch.object(self.session, 'check_landing', return_value='https://x.com/nvidia/status/1'):
            return pages.screenshot('https://x.com/nvidia/status/1', mode='post')

    def test_post_missing_in_hidden_chrome_is_taken_in_the_window(self):
        text, image = self.screenshot_with([
            ('saved', 'Saved Page ====> 1.shot.png - the post was not found, saved the whole page instead', (1280, 900)),
            ('saved', 'Saved Post ====> 2.shot.png [598x702]', (598, 702))])
        self.assertIn('Saved Post', text)
        self.assertEqual([c.visible for c in self.started], [False, True])
        self.assertIn('x.com', self.session.visible_sites)
        shots = os.listdir(os.path.join(self.tmp, 'test', 'screenshots'))
        # the whole-page fallback of the hidden try was removed and its number given back: no gap
        self.assertEqual(shots, ['1.shot.png'])

    def test_login_wall_asks_the_user_with_the_window_open(self):
        with self.assertRaises(ToolError) as raised:
            self.screenshot_with([('login_required', 'Not saved: a login prompt covers the page', None)] * 2)
        self.assertIn('The Chrome window is open in front', str(raised.exception))

    def test_page_not_found_does_not_open_the_window(self):
        with self.assertRaises(ToolError) as raised:
            self.screenshot_with([('blocked', 'Not saved: the page was not found (HTTP 404) (https://x.com/a)', None)])
        self.assertIn('HTTP 404', str(raised.exception))
        self.assertEqual([c.visible for c in self.started], [False])
        self.assertEqual(self.session.visible_sites, set())

    def test_hidden_mode_never_opens_a_window(self):
        self.session.mode = 'hidden'
        with mock.patch.object(self.session.images, 'open_search_page', return_value=False):
            with self.assertRaises(ToolError) as raised:
                self.session.open_google('https://www.google.com/search?q=x')
        self.assertIn('CUTTINGS_BROWSER=hidden', str(raised.exception))
        self.assertEqual([c.visible for c in self.started], [False])

    def test_window_is_brought_to_the_front_when_the_user_must_act(self):
        browser = self.session.get_browser('https://www.facebook.com/', visible=True)
        with mock.patch.object(self.session, 'present') as present:
            self.session.needs_user('A login prompt covers the page.')
            present.assert_called_once_with()
        # and before waiting for a CAPTCHA to be solved
        self.assertIs(self.session.images.on_captcha.__func__, sessions.Session.present)

    def test_captcha_wait_calls_the_hook_first(self):
        images = images_client.ImageSearch()
        calls = []
        images.on_captcha = lambda: calls.append('front')
        browser = mock.Mock(page_source='<form id="captcha-form">', current_url='https://www.google.com/sorry/index')
        with mock.patch.object(images_client.ImageSearch, 'is_blocked_page', return_value=False), \
                mock.patch('time.sleep'):
            images.wait_for_captcha(browser, 1)
        self.assertEqual(calls, ['front'])

    def test_an_unknown_browser_action_is_refused(self):
        with self.assertRaisesRegex(ToolError, "action is 'show', 'hide' or 'close'"):
            tools_browser.browser('open')

    def test_show_and_hide_browser(self):
        self.assertIn('open in front', tools_browser.browser('show'))
        self.assertTrue(self.started[-1].visible)
        self.assertTrue(self.session.get_browser('https://www.reuters.com/').visible)  # stays visible
        self.session.visible_sites.add('x.com')
        self.assertIn('hidden', tools_browser.browser('hide'))
        self.assertEqual(self.session.visible_sites, set())
        self.assertFalse(self.session.get_browser('https://www.reuters.com/').visible)
