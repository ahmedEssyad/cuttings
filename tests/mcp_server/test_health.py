"""Health checks and orphaned Chromes."""

import os
import time
import unittest
from unittest import mock

import pytest

pytest.importorskip('mcp')

from mcp.server.mcpserver.exceptions import ToolError  # noqa: E402

from cuttings.browser import chrome_profile, google_chrome, google_keeper  # noqa: E402
from cuttings.mcp_server import app, sandbox, versions  # noqa: E402
from cuttings.mcp_server import reliability as health  # noqa: E402
from cuttings.mcp_server.tools import health as tools_health, project  # noqa: E402
from tests.support import SessionTest  # noqa: E402


class TestHealth(unittest.TestCase):

    def test_status_errors_timeouts_and_deep(self):
        checks = [health.Check('A', 'x', lambda: ('ok', 'fine')),
                  health.Check('B', 'search', lambda: 1 / 0),
                  health.Check('C', 'y', lambda: time.sleep(3) or ('ok', 'late')),
                  health.Check('D', 'z', lambda: ('ok', 'deep only'), deep=True)]
        results = health.run_checks(checks, deep=False, timeout=1)
        self.assertEqual([(r['name'], r['status']) for r in results], [('A', 'ok'), ('B', 'down'), ('C', 'down')])
        self.assertIn('division', results[1]['detail'])
        self.assertIn('no answer in 1 s', results[2]['detail'])
        text = health.report(results)
        self.assertLess(text.index('NOT WORKING'), text.index('Working'))
        self.assertIn('Plan around: B, C.', text)
        self.assertEqual(len(health.run_checks(checks[:1] + checks[3:], deep=True)), 2)


class TestOrphans(unittest.TestCase):

    def test_only_this_tools_chrome_without_a_parent(self):
        root = '/Users/u/.cuttings'
        listing = '\n'.join([
            ' 100     1 /Applications/Google Chrome.app/Contents/MacOS/Google Chrome --remote-debugging-port=0 '
            '--user-data-dir=/Users/u/.cuttings/chrome-profile',
            ' 101   100 /Applications/Google Chrome.app/Contents/Frameworks/Helper --type=renderer '
            '--user-data-dir=/Users/u/.cuttings/chrome-profile',
            ' 200   150 /Applications/Google Chrome.app/Contents/MacOS/Google Chrome --remote-debugging-port=0 '
            '--user-data-dir=/Users/u/.cuttings/session-profiles/77',                       # has its driver
            ' 300     1 /Applications/Google Chrome.app/Contents/MacOS/Google Chrome',               # the user's
            ' 400     1 /Applications/Google Chrome.app/Contents/MacOS/Google Chrome --remote-debugging-port=9 '
            '--user-data-dir=/Users/u/other'])
        with mock.patch('subprocess.run', return_value=mock.Mock(stdout=listing)):
            self.assertEqual(chrome_profile.orphans(root), [(100, '/Users/u/.cuttings/chrome-profile')])


class TestHealthTool(SessionTest):

    def test_report_and_session_status(self):
        checks = [health.Check('Google', 'searches', lambda: ('down', 'CAPTCHA')),
                  health.Check('Yahoo Finance', 'stock_series', lambda: ('ok', 'answers'))]
        with mock.patch.object(tools_health, '_health_checks', return_value=checks):
            text = tools_health.health_check()
        self.assertIn('NOT WORKING', text)
        self.assertIn('Plan around: Google.', text)
        self.assertIn('Health (', project.session_status())
        self.addCleanup(setattr, self.session, 'health', None)


class TestTheGuardAndAnOldServer(SessionTest):
    """A server that kept running while the package was replaced under it: its Google searches failed
    ("the guard did not start") while the quick check said everything worked."""

    def google_check(self):
        return next(check for check in tools_health._health_checks() if check.name == 'Google')

    def test_the_keeper_this_server_would_start_can_be_loaded(self):
        self.assertIsNone(google_keeper.start_problem(google_chrome.PACKAGE_PARENT))

    def test_a_module_that_is_no_longer_there_is_said(self):
        with mock.patch.object(google_keeper, 'MODULE', 'cuttings.google_browser'):
            problem = google_keeper.start_problem(google_chrome.PACKAGE_PARENT)
        self.assertIn("No module named 'cuttings.google_browser'", problem)

    def test_the_quick_check_is_down_when_the_guard_cannot_start(self):
        with mock.patch.object(self.session, 'google', object()), \
                mock.patch.object(google_keeper, 'start_problem', return_value='No module named x') as tried, \
                mock.patch.object(self.session.images, 'open_url') as network:
            status, detail = self.google_check().run()
        self.assertEqual(status, 'down')
        self.assertIn("the Google browser's guard cannot start: No module named x", detail)
        tried.assert_called_once_with(google_chrome.PACKAGE_PARENT)
        network.assert_not_called()

    def test_the_keeper_log_gives_the_reason_of_a_failed_start(self):
        with open(os.path.join(self.tmp, 'keeper.log'), 'w') as f:
            f.write('Traceback ...\n/venv/bin/python: No module named cuttings.google_browser\n\n')
        self.assertEqual(google_keeper.last_said(self.tmp), '/venv/bin/python: No module named cuttings.google_browser')
        self.assertEqual(google_keeper.last_said(os.path.join(self.tmp, 'none')), '')

    def test_an_old_server_says_so_in_the_check_and_in_a_failure(self):
        self.assertEqual(versions.stale(), '')
        with mock.patch.object(versions, 'changed_since_start', return_value=versions.STARTED + 3600):
            self.assertIn('Reconnect the MCP server', versions.stale())
            checks = dict((check.name, check) for check in tools_health._health_checks())
            status, detail = checks['This connection'].run()
            self.assertEqual(status, 'degraded')
            self.assertIn('still runs that code', detail)

            def tool():
                raise RuntimeError("the Google browser's guard did not start")
            with self.assertRaises(ToolError) as raised:
                app._explained(tool)()
        self.assertIn('Likely cause: this connection was started on', str(raised.exception))
        self.assertIn('then try again', str(raised.exception))

    def test_limited_is_not_everything_works(self):
        results = health.run_checks([health.Check('This connection', 'tools', lambda: ('degraded', 'old')),
                                     health.Check('Disk', 'downloads', lambda: ('ok', 'free'))])
        self.assertIn('Nothing is down; limited: This connection.', health.report(results))
        self.assertIn('Everything checked works.', health.report(results[1:]))


class TestSoundFiles(SessionTest):

    def probe(self, out):
        return mock.patch.object(sandbox, 'run_media', return_value=mock.Mock(stdout=out))

    def test_a_sound_file_is_read(self):
        with self.probe('duration=21.034\nformat_name=mp3\nduration=21.034\n'):
            self.assertEqual(sandbox.probe_sound('/p/sound.mp3'), (21.034, 'mp3'))

    def test_the_length_is_the_sounds_not_the_longer_picture_track(self):
        with self.probe('duration=21.000\nformat_name=mov,mp4,m4a,3gp,3g2,mj2\nduration=84.000\n'):
            self.assertEqual(sandbox.probe_sound('/p/wrapped.mp4')[0], 21.0)

    def test_a_sound_whose_own_length_is_not_said_takes_the_files(self):
        with self.probe('duration=N/A\nformat_name=matroska,webm\nduration=12.5\n'):
            self.assertEqual(sandbox.probe_sound('/p/a.webm')[0], 12.5)

    def test_no_sound_and_other_files(self):
        with self.probe('format_name=mov,mp4,m4a,3gp,3g2,mj2\nduration=5.0\n'), self.assertRaisesRegex(ToolError, 'has no sound'):
            sandbox.probe_sound('/p/silent.mp4')
        with self.probe('format_name=png_pipe\n'), self.assertRaisesRegex(ToolError, 'not a video or sound file'):
            sandbox.probe_sound('/p/picture.png')
