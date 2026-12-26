"""A CAPTCHA waits for the user: its window is kept and no tool closes it; only its site waits - every other site is
opened in another Chrome meanwhile."""

from unittest import mock

import pytest

from mcp.server.mcpserver.exceptions import ToolError

pytest.importorskip('mcp')
pytest.importorskip('PIL')

from cuttings.browser import chrome_profile  # noqa: E402
from cuttings.mcp_server import failures  # noqa: E402
from cuttings.mcp_server.tools import browser as tools_browser, project  # noqa: E402
from tests.mcp_server.test_browser_modes import ModeTest  # noqa: E402
from tests.mcp_server.test_google_identity import FakeGoogle  # noqa: E402

CAPTCHA_PAGE = '<form id="captcha-form">'


class TestCheckInTheSessionChrome(ModeTest):

    def setUp(self):
        ModeTest.setUp(self)
        self.addCleanup(setattr, self.session, 'parked', None)
        self.addCleanup(setattr, self.session, 'browser', None)
        self.addCleanup(setattr, self.session, 'profile_copy', None)
        patcher = mock.patch.object(chrome_profile, 'copy_profile', side_effect=lambda source, target: target)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.chrome = self.session.get_browser('https://www.google.com/search?q=x', visible=True)
        self.chrome.page_source, self.chrome.current_url = CAPTCHA_PAGE, 'https://www.google.com/sorry/index'

    def shown(self):
        return str(self.session.captcha_error())

    def test_the_message_says_a_captcha_is_shown_and_the_window_stays(self):
        message = self.shown()
        self.assertTrue(message.startswith('CAPTCHA shown: '))
        self.assertIn('stays open', message)
        self.assertFalse(self.chrome.quit_called)

    def test_its_site_waits_and_other_sites_go_on(self):
        message = self.shown()
        with self.assertRaises(ToolError) as raised:
            self.session.get_browser('https://www.google.com/search?q=y')    # the site that shows the check
        self.assertEqual(str(raised.exception), self.session.parked['message'])
        other = self.session.get_browser('https://www.reuters.com/a')       # another site: another Chrome
        self.assertIsNot(other, self.chrome)
        self.assertFalse(other.visible)
        self.assertEqual(len(self.started), 2)
        self.assertFalse(self.chrome.quit_called)
        self.assertTrue(message.startswith('CAPTCHA shown: '))
        self.assertIn('Only google.com waits', message)

    def test_once_solved_its_window_is_the_session_chrome_again(self):
        self.shown()
        other = self.session.get_browser('https://www.reuters.com/a')
        self.chrome.page_source, self.chrome.current_url = '<html>results</html>', 'https://www.google.com/search?q=x'
        self.session.visible_sites.add('reuters.com')
        self.assertIs(self.session.get_browser('https://www.reuters.com/a'), self.chrome)
        self.assertIsNone(self.session.parked)
        self.assertTrue(other.quit_called)

    def test_a_window_the_user_closed_stops_the_wait(self):
        self.shown()
        closed = mock.Mock()
        type(closed).current_url = mock.PropertyMock(side_effect=OSError('no such window'))
        self.session.parked['browser'] = closed
        self.assertIsNone(self.session.check_waiting())
        self.assertIsNone(self.session.parked)

    def test_close_and_hide_leave_it(self):
        self.shown()
        for action in ('close', 'hide'):
            with self.assertRaises(ToolError) as raised:
                tools_browser.browser(action)
            self.assertTrue(str(raised.exception).startswith('Not closed. CAPTCHA shown: '))
        self.assertFalse(self.chrome.quit_called)
        self.assertIs(self.session.parked['browser'], self.chrome)

    def test_session_status_says_it(self):
        self.shown()
        status = project.session_status()
        self.assertIn('CAPTCHA shown: ', status)
        self.assertIn('only google.com waits', status)

    def test_a_second_check_elsewhere_is_left_not_kept(self):
        self.shown()
        second = self.session.get_browser('https://www.example.org/a', visible=True)
        second.page_source, second.current_url = CAPTCHA_PAGE, 'https://www.example.org/a'
        message = str(self.session.needs_user('The site shows a check.'))
        self.assertIn('one already waits for the user on google.com', message)
        self.assertTrue(second.quit_called)
        self.assertIs(self.session.parked['browser'], self.chrome)

    def test_a_login_or_a_refusal_keeps_nothing(self):
        self.chrome.page_source, self.chrome.current_url = '<html>log in</html>', 'https://x.com/a'
        message = str(self.session.needs_user('A login prompt covers the page; the user has to log in.'))
        self.assertIn('The Chrome window is open in front', message)
        self.assertIsNone(self.session.parked)
        self.assertEqual(tools_browser.browser('close'), 'Chrome closed.')


class TestGoogleBrowserCaptcha(ModeTest):

    def setUp(self):
        ModeTest.setUp(self)
        self.google = FakeGoogle(mock.Mock(), captcha=True)
        self.google.closed = 0
        self.google.close = lambda: setattr(self.google, 'closed', self.google.closed + 1)
        self.google.running = lambda: {'pid': 1}
        self.google.set_pinned = lambda pinned: None
        self.addCleanup(setattr, self.session, 'google', self.session.google)
        self.session.google = self.google
        with self.assertRaises(ToolError):
            self.session.google_page('https://www.google.com/search?q=x', lambda b: 'never read')

    def test_close_browser_leaves_the_google_window(self):
        with self.assertRaises(ToolError) as raised:
            tools_browser.browser('close', google=True)
        self.assertIn("The Google browser's window is in front and stays open", str(raised.exception))
        self.assertEqual(self.google.closed, 0)

    def test_hide_browser_leaves_it_shown(self):
        hidden = self.google.hidden
        self.assertIn('its CAPTCHA waits for the user', tools_browser.browser('hide'))
        self.assertEqual(self.google.hidden, hidden)

    def test_solved_it_closes_as_asked(self):
        self.google.captcha = False
        self.assertEqual(tools_browser.browser('close', google=True), 'Chrome and the Google browser closed.')
        self.assertEqual(self.google.closed, 1)


def test_one_wording_for_every_tool():
    assert failures.captcha_message('A site asks.').startswith('CAPTCHA shown: A site asks. The Chrome window is in front')
