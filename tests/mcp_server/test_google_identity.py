"""The server sends every Google request through the lane, with one identity."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

import pytest

from mcp.server.mcpserver.exceptions import ToolError

pytest.importorskip('mcp')

from cuttings.browser import chrome_profile, mac_chrome, shared_files  # noqa: E402
from cuttings.mcp_server import browsing, links, main  # noqa: E402
from cuttings.search import google_links, google_params  # noqa: E402
from tests.support import SessionTest  # noqa: E402


class FakeGoogle(object):
    """The parts of GoogleBrowser the server uses."""

    def __init__(self, driver, captcha=False):
        import threading
        self.driver, self.captcha, self.thread_lock = driver, captcha, threading.RLock()
        self.shown = self.hidden = 0
        self.profile = '/tmp/google-profile'

    def attach(self):
        return self.driver

    def pinned(self):
        return False

    def hide(self):
        self.hidden += 1

    def show(self):
        self.shown += 1
        return True

    def blocked(self, driver):
        return self.captcha

    def captcha_solved(self):
        return not self.captcha

    def touch(self):
        pass

    def running(self):
        return None


class TestServerUsesTheLane(SessionTest):

    def setUp(self):
        SessionTest.setUp(self)
        self.driver = mock.Mock(page_source='<html>results</html>', current_url='https://www.google.com/search?q=x')
        self.google = FakeGoogle(self.driver)
        self.session.google, self.session.mode = self.google, 'auto'

    def test_search_goes_through_the_google_browser_hidden(self):
        found = self.session.google_page('https://www.google.com/search?q=x', lambda b: b.page_source)
        self.assertEqual(found, '<html>results</html>')
        self.assertEqual(self.google.hidden, 1)
        self.assertEqual(self.session.lane.state()['recent'].__len__(), 1)

    def test_captcha_shows_its_window_and_stops_all_google_requests(self):
        self.google.captcha = True
        with self.assertRaises(ToolError) as raised:
            self.session.google_page('https://www.google.com/search?q=x', lambda b: 'never read')
        self.assertIn("CAPTCHA shown: Google asks", str(raised.exception))
        self.assertEqual(self.google.shown, 1)
        self.driver.get.reset_mock()
        with self.assertRaises(ToolError):
            self.session.google_page('https://www.google.com/search?q=y', lambda b: 'never read')
        self.driver.get.assert_not_called()   # nothing sent while the CAPTCHA waits
        self.google.captcha = False            # the user solved it
        self.assertEqual(self.session.google_page('https://www.google.com/search?q=y', lambda b: 'read'), 'read')

    def test_paging_inside_one_search_is_paced(self):
        self.session.lane.spacing = 5
        slept = []
        self.session.lane.sleep = slept.append

        def run(browser, visible):
            browser.get('https://www.google.com/search?q=x&start=0')
            browser.get('https://www.google.com/search?q=x&start=10')
            browser.get('https://www.example.com/not-google')
            return ['r']
        self.assertEqual(self.session.google_search(run, 'news: x'), ['r'])
        self.assertEqual(len(slept), 1)
        self.assertEqual(json.loads(open(self.session.lane.log_path).readlines()[-1])['pages'], 2)

    def test_lookups_go_through_the_lane_and_report_why_not(self):
        self.session.google = None
        with mock.patch.object(google_links, 'resolve_patiently',
                               return_value=('https://www.google.com/goto?url=1', 40)):
            real, why = links.google_link('https://www.google.com/goto?url=1')
        self.assertIn('wait longer', why)
        with self.assertRaises(ToolError) as raised:
            browsing.open_page('https://www.google.com/goto?url=1')   # paused now: never opened in Chrome
        self.assertIn('could not be looked up now', str(raised.exception))

    def test_the_google_browser_is_never_closed_as_an_orphan(self):
        self.google.profile = os.path.join(os.path.dirname(self.session.chrome_profile), 'google', 'profile')
        with mock.patch.object(chrome_profile, 'orphans',
                               return_value=[(999999, os.path.abspath(self.google.profile))]), \
                mock.patch.object(os, 'kill') as kill:
            main._close_orphans()
        kill.assert_not_called()


class TestIdentity(unittest.TestCase):

    def test_user_agent_is_the_installed_chromes(self):
        self.assertEqual(google_params.chrome_user_agent(158, 'darwin'),
                         'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) '
                         'Chrome/158.0.0.0 Safari/537.36')
        self.assertIn('Windows NT 10.0', google_params.chrome_user_agent(158, 'win32'))
        self.assertIn('X11; Linux x86_64', google_params.chrome_user_agent(158, 'linux'))

    def test_headless_start_has_no_webdriver_script_and_a_real_user_agent(self):
        browser = mock.Mock()
        with mock.patch('selenium.webdriver.Chrome', return_value=browser) as chrome, \
                mock.patch.object(google_params, 'chrome_user_agent', return_value='UA/158'), \
                mock.patch.dict(sys.modules, {'webdriver_manager': None, 'webdriver_manager.chrome': None}):
            from cuttings.search.images.client import ImageSearch
            ImageSearch().start_browser(None, show_browser=False, exit_on_error=False)
        arguments = chrome.call_args.kwargs['options'].arguments
        self.assertIn('--user-agent=UA/158', arguments)
        self.assertIn('--disable-blink-features=AutomationControlled', arguments)
        scripts = [c for c in browser.execute_cdp_cmd.call_args_list if c.args[0] == 'Page.addScriptToEvaluateOnNewDocument']
        self.assertEqual(scripts, [])
        metrics = [c.args[1] for c in browser.execute_cdp_cmd.call_args_list if c.args[0] == 'Emulation.setDeviceMetricsOverride']
        self.assertGreaterEqual(metrics[0]['screenWidth'], google_params.HEADLESS_WINDOW[0])

    def test_prefs_written_before_start(self):
        profile = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, profile)
        os.makedirs(os.path.join(profile, 'Default'))
        with open(os.path.join(profile, 'Default', 'Preferences'), 'w') as f:
            json.dump({'profile': {'name': 'Mine'}, 'other': 1}, f)
        mac_chrome.write_prefs(profile, 'fr-FR,fr')
        prefs = json.load(open(os.path.join(profile, 'Default', 'Preferences')))
        self.assertEqual((prefs['profile']['name'], prefs['other']), ('Mine', 1))   # kept
        self.assertEqual(prefs['webrtc']['ip_handling_policy'], 'disable_non_proxied_udp')
        self.assertEqual(prefs['intl']['accept_languages'], 'fr-FR,fr')
        self.assertTrue(prefs['profile']['exited_cleanly'])

    def test_an_ended_child_is_not_alive(self):
        child = subprocess.Popen([sys.executable, '-c', 'pass'])
        time.sleep(0.5)   # ended, not reaped: a zombie
        self.assertFalse(shared_files.pid_alive(child.pid))
