"""sign_in / sign_out and the signed-in sites' browsers, with a fake Chrome: the window opens for the user,
the session is confirmed from cookies, reading is refused or paced, a check stops traffic, a login page
ends the session, and downloads get only that site's cookies."""

import os
import shutil
import sys
import tempfile
import threading
import unittest
from unittest import mock

import pytest

pytest.importorskip('mcp')

from mcp.server.mcpserver.exceptions import ToolError  # noqa: E402

from cuttings.browser import accounts, google_lane, shared_files  # noqa: E402
from cuttings.mcp_server import accounts_browsers  # noqa: E402
from cuttings.mcp_server.saving import cookies  # noqa: E402
from cuttings.mcp_server.tools import accounts as account_tools, browser as browser_tools  # noqa: E402
from cuttings.search.videos import client as videos_client  # noqa: E402
from tests import support  # noqa: E402

TOKEN = {'domain': '.x.com', 'name': 'auth_token', 'value': 'secret', 'expires': -1}


class FakeDriver(object):
    def __init__(self):
        self.current_url, self.page_source, self.cookies, self.opened = 'about:blank', '', [], []

    def get(self, url):
        self.opened.append(url)
        self.current_url = url

    def execute_cdp_cmd(self, command, params):
        return {'cookies': list(self.cookies)}

    def execute_script(self, script):
        return '/research_desk'


class FakeBrowser(object):
    def __init__(self):
        self.driver, self.is_running, self.is_pinned, self.shown = FakeDriver(), False, False, 0
        self.thread_lock, self.closed = threading.RLock(), False

    def running(self):
        return {'pid': 1} if self.is_running else None

    def attach(self, one_tab=True):
        self.is_running = True
        self.one_tab = one_tab
        return self.driver

    def set_pinned(self, value):
        self.is_pinned = value

    def pinned(self):
        return self.is_pinned

    def show(self):
        self.shown += 1

    def hide(self):
        pass

    def touch(self):
        pass

    def close(self):
        self.closed = True


class SignedInSites(unittest.TestCase):

    def setUp(self):
        self.home = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.home)
        self.browser = FakeBrowser()
        self.lane = google_lane.GoogleLane(os.path.join(self.home, 'x'), spacing=0, per_hour=60, sleep=lambda s: None,
                                           name='X')
        os.makedirs(os.path.join(self.home, 'x'))
        for patch in (mock.patch.object(accounts, 'HOME', self.home),
                      mock.patch.object(accounts_browsers, 'browser_of', return_value=self.browser),
                      mock.patch.object(accounts_browsers, 'lane_of', return_value=self.lane),
                      mock.patch.object(accounts_browsers, 'available', return_value='')):
            patch.start()
            self.addCleanup(patch.stop)

    def signed_in(self):
        """The state a confirmed sign-in leaves: the record, and the site's Chrome running."""
        shared_files.write_json(os.path.join(self.home, 'x', 'account.json'), {'signed_in_at': 1, 'handle': '@desk'})
        shared_files.write_json(os.path.join(self.home, 'x', 'browser.json'), {'pid': 1})
        self.browser.is_running = True
        self.browser.driver.cookies = [TOKEN]

    def test_first_call_opens_the_login_window_for_the_user(self):
        reply = account_tools.sign_in('X')
        self.assertEqual(self.browser.driver.opened, ['https://x.com/i/flow/login'])
        self.assertTrue(self.browser.is_pinned)
        self.assertEqual(self.browser.shown, 1)
        account_tools.sign_in('x')
        self.assertFalse(self.browser.one_tab)      # a sign-in popup (Google, Apple, a code) is left open
        self.assertIn('Ask the user to sign in there', reply)
        self.assertIn('not their own', reply)
        self.assertFalse(account_tools.sign_in('x').startswith('Signed in'))   # nothing changed: still waiting

    def test_second_call_confirms_from_the_cookies_and_hides(self):
        self.browser.is_running = True
        self.browser.driver.cookies = [TOKEN, {'domain': '.bank.example', 'name': 'auth_token', 'value': 'x'}]
        reply = account_tools.sign_in('twitter')
        self.assertIn('Signed in to X as @research_desk', reply)
        self.assertFalse(self.browser.is_pinned)
        self.assertEqual(accounts_browsers.record('x')['handle'], '@research_desk')
        self.assertNotIn('secret', open(os.path.join(self.home, 'x', 'account.json')).read())   # no cookie values

    def test_a_security_check_stops_traffic_until_the_user_deals_with_it(self):
        self.browser.is_running = True
        self.browser.driver.current_url = 'https://x.com/account/access'
        reply = account_tools.sign_in('x')
        self.assertIn('security check', reply)
        self.assertTrue(self.lane.captcha_waiting())
        self.signed_in()
        self.browser.driver.current_url = 'https://x.com/account/access'
        with self.assertRaises(ToolError) as refused:
            accounts_browsers.read_page('x', 'https://x.com/nasa', lambda d: d.page_source)
        self.assertIn('Nothing more is sent to X', str(refused.exception))
        self.assertEqual(self.browser.driver.opened, [])       # nothing was sent

    def test_reading_is_refused_before_sign_in_and_for_pages_that_act(self):
        with self.assertRaises(ToolError) as before:
            accounts_browsers.read_page('x', 'https://x.com/nasa', lambda d: '')
        self.assertIn('sign_in("x") first', str(before.exception))
        self.signed_in()
        with self.assertRaises(ToolError) as acting:
            accounts_browsers.read_page('x', 'https://x.com/compose/post', lambda d: '')
        self.assertIn('acts for the account', str(acting.exception))
        self.assertEqual(self.browser.driver.opened, [])

    def test_a_signed_in_read_is_paced_and_guarded_inside(self):
        self.signed_in()

        def reader(driver):
            driver.get('https://x.com/nasa/status/2')          # a second page: counted as a request
            with self.assertRaises(ToolError):
                driver.get('https://x.com/messages')            # refused even from inside a reader
            return 'read'
        self.assertEqual(accounts_browsers.read_page('x', 'https://x.com/nasa', reader), 'read')
        self.assertEqual(self.browser.driver.opened, ['https://x.com/nasa', 'https://x.com/nasa/status/2'])
        self.assertEqual(len(self.lane.state()['recent']), 2)
        self.assertEqual(self.browser.driver.get.__func__, FakeDriver.get)   # the guard is taken off afterwards

    def test_a_login_page_ends_the_session(self):
        self.signed_in()
        os.remove(os.path.join(self.home, 'x', 'browser.json'))
        shared_files.write_json(os.path.join(self.home, 'x', 'browser.json'), {'pid': 1})
        with mock.patch.object(FakeDriver, 'get', lambda d, url: setattr(d, 'current_url', 'https://x.com/i/flow/login')):
            with self.assertRaises(ToolError) as ended:
                accounts_browsers.read_page('x', 'https://x.com/nasa', lambda d: '')
        self.assertIn('sign_in("x") again', str(ended.exception))
        self.assertFalse(accounts_browsers.status('x')['signed_in'])
        self.assertIn('not signed in (the session ended', accounts_browsers.describe('x'))

    def test_sign_out_deletes_the_profile_and_record(self):
        self.signed_in()
        os.makedirs(os.path.join(self.home, 'x', 'profile', 'Default'))
        reply = account_tools.sign_out('x')
        self.assertFalse(os.path.exists(os.path.join(self.home, 'x', 'profile')))
        self.assertEqual(accounts_browsers.record('x'), {})
        self.assertIn("listed on X's side", reply)

    def test_status_line(self):
        self.assertIn('X: not signed in', accounts_browsers.status_line())
        self.signed_in()
        self.assertIn('X: signed in as @desk', accounts_browsers.status_line())

    def test_downloads_get_only_that_sites_cookies_once_signed_in(self):
        self.assertIsNone(cookies.provider_for('https://x.com/nasa/status/1'))
        self.assertIs(cookies.provider_for('https://youtu.be/x'), cookies.youtube_cookies)
        self.signed_in()
        self.browser.driver.cookies = [TOKEN, {'domain': '.bank.example', 'name': 'session', 'value': 'b'}]
        path = cookies.provider_for('https://x.com/nasa/status/1')()
        self.addCleanup(shutil.rmtree, os.path.dirname(path))
        text = open(path).read()
        self.assertIn('auth_token', text)
        self.assertNotIn('bank.example', text)
        self.assertEqual(oct(os.stat(path).st_mode & 0o777), '0o600')
        self.assertIsNone(cookies.provider_for('https://example.com/video.mp4'))


class OtherTools(unittest.TestCase):

    def test_show_browser_sends_x_and_facebook_to_sign_in(self):
        with self.assertRaises(ToolError) as sent:
            browser_tools.browser('show', 'https://x.com/i/flow/login')
        self.assertIn('sign_in("x")', str(sent.exception))

    def test_unknown_site(self):
        with self.assertRaises(ToolError) as unknown:
            account_tools.sign_in('instagram')
        self.assertIn('facebook, pinterest, tiktok, x', str(unknown.exception))

    def test_a_site_asking_to_log_in_gets_the_cookies_try(self):
        fake, seen = mock.MagicMock(), []
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp)
        saved = support.png_file(os.path.join(tmp, '1.clip.mp4'), 4, 4)

        def youtube_dl(options):
            seen.append(dict(options))
            return fake.instance
        fake.YoutubeDL.side_effect = youtube_dl
        fake.instance.__enter__.return_value.extract_info.side_effect = [
            Exception('ERROR: [twitter] 1: NSFW tweet requires authentication. Use --cookies'),
            {'requested_downloads': [{'filepath': saved}]}]
        folder = tempfile.mkdtemp(prefix='cuttings-cookies-')
        path = os.path.join(folder, 'cookies.txt')
        open(path, 'w').close()
        with mock.patch.dict(sys.modules, {'yt_dlp': fake}):
            status, _, _ = videos_client.VideoSearch().download_video(
                'https://x.com/a/status/1', tmp, 1, cookie_provider=lambda: path)
        self.assertEqual(status, 'success')
        self.assertEqual(seen[1]['cookiefile'], path)
        self.assertFalse(os.path.exists(folder))      # deleted after use


class LoggedOutReading(SignedInSites):
    """A site read without an account (TikTok): no sign-in needed; a login page is said, not a session end."""

    def setUp(self):
        SignedInSites.setUp(self)
        os.makedirs(os.path.join(self.home, 'tiktok'))
        self.lane = google_lane.GoogleLane(os.path.join(self.home, 'tiktok'), spacing=0, per_hour=40,
                                           sleep=lambda s: None, name='TikTok')
        accounts_browsers.lane_of.return_value = self.lane

    def test_read_without_signing_in(self):
        self.assertEqual(accounts_browsers.read_page('tiktok', 'https://www.tiktok.com/@nasa', lambda d: 'read'), 'read')
        self.assertIn('TikTok: read logged out', accounts_browsers.describe('tiktok'))

    def test_a_login_page_is_said_and_actions_refused(self):
        with mock.patch.object(FakeDriver, 'get', lambda d, url: setattr(d, 'current_url', 'https://www.tiktok.com/login')):
            with self.assertRaises(ToolError) as asked:
                accounts_browsers.read_page('tiktok', 'https://www.tiktok.com/@nasa', lambda d: '')
        self.assertIn('asks to log in for this page', str(asked.exception))
        with self.assertRaises(ToolError):
            accounts_browsers.read_page('tiktok', 'https://www.tiktok.com/upload', lambda d: '')
        self.assertTrue(accounts.checkpoint('tiktok', 'https://www.tiktok.com/@a', '<div id="captcha-verify-container">'))
