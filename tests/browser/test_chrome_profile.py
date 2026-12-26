"""Several sessions and one Chrome profile: a copy when it is in use, clear errors, idle Chrome closed."""

import os
import shutil
import socket
import tempfile
import time
import unittest
from unittest import mock

import pytest

pytest.importorskip('mcp')

from mcp.server.mcpserver.exceptions import ToolError  # noqa: E402

from cuttings.browser import chrome_profile  # noqa: E402
from cuttings.mcp_server import main, state  # noqa: E402
from tests.support import FakeChrome, SessionTest  # noqa: E402


def lock(profile, pid, host=None):
    os.makedirs(profile, exist_ok=True)
    os.symlink('%s-%d' % (host or socket.gethostname(), pid), os.path.join(profile, 'SingletonLock'))


class TestLockAndCopy(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp)
        self.profile = os.path.join(self.tmp, 'chrome-profile')

    def test_lock_owner(self):
        self.assertIsNone(chrome_profile.lock_owner(self.profile))           # no folder
        lock(self.profile, os.getpid())
        self.assertEqual(chrome_profile.lock_owner(self.profile), (socket.gethostname(), os.getpid()))

    def test_lock_of_a_chrome_that_has_ended_is_free(self):
        lock(self.profile, 999999)
        self.assertIsNone(chrome_profile.lock_owner(self.profile))

    def test_lock_from_another_computer_counts_as_in_use(self):
        lock(self.profile, 999999, host='other-mac.local')
        self.assertEqual(chrome_profile.lock_owner(self.profile), ('other-mac.local', 999999))

    def test_copy_keeps_cookies_not_caches_or_locks(self):
        os.makedirs(os.path.join(self.profile, 'Default', 'Cache'))
        os.makedirs(os.path.join(self.profile, 'Default', 'Code Cache'))
        for name in ('Default/Cookies', 'Default/Preferences', 'Local State', 'Default/Cache/data_1',
                     'BrowserMetrics-spare.pma'):
            with open(os.path.join(self.profile, name), 'w') as f:
                f.write('x')
        lock(self.profile, os.getpid())
        copy = chrome_profile.copy_profile(self.profile, os.path.join(self.tmp, 'copies', '123'))
        self.assertTrue(os.path.exists(os.path.join(copy, 'Default', 'Cookies')))
        self.assertTrue(os.path.exists(os.path.join(copy, 'Local State')))
        for gone in ('Default/Cache', 'Default/Code Cache', 'SingletonLock', 'BrowserMetrics-spare.pma'):
            self.assertFalse(os.path.lexists(os.path.join(copy, gone)), gone)
        self.assertEqual(os.stat(copy).st_mode & 0o777, 0o700)
        self.assertIsNone(chrome_profile.lock_owner(copy))

    def test_stale_copies_removed_live_ones_kept(self):
        folder = os.path.join(self.tmp, 'session-profiles')
        for name in ('999999', str(os.getpid())):
            os.makedirs(os.path.join(folder, name))
        self.assertEqual(chrome_profile.remove_stale_copies(folder), ['999999'])
        self.assertEqual(os.listdir(folder), [str(os.getpid())])


class TestSessionProfile(SessionTest):

    def setUp(self):
        SessionTest.setUp(self)
        self.other = mock.patch.object(chrome_profile, 'pid_alive', side_effect=lambda pid: pid == 4242)
        self.other.start()
        self.addCleanup(self.other.stop)
        self.used = []
        self.addCleanup(self.session.drop_profile_copy)

    def start(self, chromedriver, show, profile, *args, **kwargs):
        self.assertFalse(kwargs.get('exit_on_error', True))
        self.used.append(profile)
        return FakeChrome(show)

    def test_free_profile_is_used_directly(self):
        with mock.patch.object(self.session.images, 'start_browser', side_effect=self.start):
            self.session.start_chrome(False)
        self.assertEqual(self.used, [self.session.chrome_profile])
        self.assertIsNone(self.session.profile_copy)

    def test_profile_in_use_gives_a_copy(self):
        lock(self.session.chrome_profile, 4242)
        with mock.patch.object(self.session.images, 'start_browser', side_effect=self.start):
            self.session.start_chrome(False)
            self.session.start_chrome(True)   # later starts (window <-> hidden) keep the same copy
        copy = self.session.profile_copy
        self.assertEqual(self.used, [copy, copy])
        self.assertEqual(os.path.basename(copy), str(os.getpid()))
        self.assertIn('in use by another session (Chrome process 4242)', self.session.profile_note)
        self.session.drop_profile_copy()
        self.assertFalse(os.path.exists(copy))

    def test_race_retries_with_a_copy(self):
        """Both sessions saw the profile free; the other one's Chrome won."""
        def start(chromedriver, show, profile, *args, **kwargs):
            self.used.append(profile)
            if profile == self.session.chrome_profile:
                lock(profile, 4242)
                raise Exception('Message: session not created: Chrome instance exited.')
            return FakeChrome(show)
        with mock.patch.object(self.session.images, 'start_browser', side_effect=start):
            self.session.start_chrome(False)
        self.assertEqual(self.used, [self.session.chrome_profile, self.session.profile_copy])

    def test_copy_also_in_use_says_so(self):
        def start(chromedriver, show, profile, *args, **kwargs):
            lock(profile, 4242)
            raise Exception('Message: session not created: Chrome instance exited.')
        os.makedirs(self.session.chrome_profile)
        with mock.patch.object(self.session.images, 'start_browser', side_effect=start):
            with self.assertRaises(ToolError) as error:
                self.session.start_chrome(False)
        self.assertIn('in use by another session (Chrome process 4242)', str(error.exception))
        self.assertNotIn('installed', str(error.exception))

    def test_other_failures_give_the_reason(self):
        with mock.patch.object(self.session.images, 'start_browser',
                               side_effect=Exception('Message: unknown error: cannot find Chrome binary')):
            with self.assertRaises(ToolError) as error:
                self.session.start_chrome(False)
        self.assertIn('cannot find Chrome binary', str(error.exception))


class TestIdleChrome(SessionTest):

    def setUp(self):
        SessionTest.setUp(self)
        saved = (self.session.idle_close, self.session.browser_visible, self.session.last_used)
        self.addCleanup(lambda: setattr(self.session, 'idle_close', saved[0]) or
                        setattr(self.session, 'browser_visible', saved[1]) or
                        setattr(self.session, 'last_used', saved[2]))
        self.session.idle_close, self.session.browser_visible = 600, False
        self.chrome = self.session.browser = FakeChrome(False)

    def test_hidden_chrome_closed_after_idle_time(self):
        now = time.time()
        self.session.last_used = now - 599
        self.assertFalse(self.session.close_if_idle(now))
        self.assertIsNotNone(self.session.browser)
        self.session.last_used = now - 601
        self.assertTrue(self.session.close_if_idle(now))
        self.assertIsNone(self.session.browser)
        self.assertTrue(self.chrome.quit_called)

    def test_window_and_busy_chrome_stay(self):
        now = time.time()
        self.session.last_used = now - 3600
        self.session.browser_visible = True
        self.assertFalse(self.session.close_if_idle(now))
        self.session.browser_visible = False
        with self.session.browser_lock():          # a tool is using it
            self.session.last_used = now - 3600
            import threading
            closed = []
            t = threading.Thread(target=lambda: closed.append(self.session.close_if_idle(now)))
            t.start()
            t.join()
            self.assertEqual(closed, [False])
        self.assertIsNotNone(self.session.browser)

    def test_using_chrome_resets_the_clock(self):
        self.session.last_used = 0
        with self.session.browser_lock():
            pass
        self.assertFalse(self.session.close_if_idle())

    def test_zero_means_never(self):
        self.session.idle_close, self.session.last_used = 0, 0
        self.assertFalse(self.session.close_if_idle())


class TestSessionEnd(unittest.TestCase):

    def test_server_ends_when_its_session_is_gone(self):
        stop = mock.Mock()
        stop.wait.side_effect = [False, True]
        with mock.patch.object(os, 'getppid', return_value=1), \
                mock.patch.object(main, '_shutdown') as shutdown, \
                mock.patch.object(os, '_exit', side_effect=SystemExit) as exit_:
            with self.assertRaises(SystemExit):
                main._watch(12345, stop, check=0)
        shutdown.assert_called_once()
        exit_.assert_called_once_with(0)

    def test_watch_closes_idle_chrome_while_session_lives(self):
        stop = mock.Mock()
        stop.wait.side_effect = [False, False, True]
        with mock.patch.object(os, 'getppid', return_value=12345), \
                mock.patch.object(state.session, 'close_if_idle') as idle:
            main._watch(12345, stop, check=0)
        self.assertEqual(idle.call_count, 2)
