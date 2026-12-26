"""capture_quote and video_frames."""

import os
import shutil
import unittest
from unittest import mock

import pytest

from mcp.server.mcpserver.exceptions import ToolError

import time as _time

pytest.importorskip('mcp')
pytest.importorskip('PIL')

from cuttings.capture import blocking, clean_crops, cookie_banners, page_shots  # noqa: E402
from cuttings.mcp_server import browsing, page_scripts  # noqa: E402
from cuttings.mcp_server.tools import frames as tools_frames, quote  # noqa: E402
from tests import support  # noqa: E402


# ------------------------------------------------------------------ phase 2
class QuoteBrowser(object):
    """A loaded article: FIND_QUOTE_JS finds the passage or not, MEASURE_QUOTE_JS gives its area
    (clip) and what covers it."""

    def __init__(self, clip, covered=None):
        self.clip = clip
        self.covered = covered
        self.current_url = 'https://www.reuters.com/one'
        self.title = 'Story'
        self.scripts = []

    def execute_script(self, script, *args):
        self.scripts.append(script)
        if script is page_scripts.FIND_QUOTE_JS:
            return {'found': True, 'count': 1} if self.clip else {'found': False, 'count': 0}
        if script is page_scripts.MEASURE_QUOTE_JS:
            return dict(self.clip, covered=self.covered) if self.clip else None
        return None

    def get(self, url):
        pass


class TestCaptureQuote(support.SessionTest):

    def capture(self, clip, text='Huang was not facing any criminal charges', covered=None, highlight=True):
        browser = QuoteBrowser(clip, covered)
        self.session.browser = browser

        def save_png(b, path, area, scale=1):
            # a capture with the highlight colour in it, or without (the page moved)
            support.png_file(path, int(area['width']), int(area['height']), quote.HIGHLIGHT_RGB if highlight else 'red')

        with mock.patch.object(browsing, 'open_page', return_value=browser.current_url), \
                mock.patch.object(blocking, 'page_blocked_reason', return_value=None), \
                mock.patch.object(cookie_banners, 'handle_cookie_banner', return_value=None), \
                mock.patch.object(page_shots, 'scroll_for_lazy_images'), \
                mock.patch.object(page_shots, 'save_png', side_effect=save_png), \
                mock.patch.object(_time, 'sleep'):
            return browser, quote.capture_quote('https://www.reuters.com/one', text)

    def test_quote_is_captured_and_recorded(self):
        browser, (text, image) = self.capture({'x': 40, 'y': 900, 'width': 720, 'height': 230})
        self.assertIn('Highlighted the passage', text)
        self.assertEqual(support.jpeg_size(image), ('JPEG', (720, 230)))
        entry = self.manifest()[0]
        self.assertEqual((entry['type'], entry['quote']), ('quote', 'Huang was not facing any criminal charges'))
        self.assertTrue(os.path.basename(entry['file']).startswith('1.quote - reuters.com - Huang was not'))
        # the highlight is removed again and hidden banners are shown again
        self.assertTrue(any("CSS.highlights.delete('cuttings-quote')" in script for script in browser.scripts[-3:]))
        self.assertIn(clean_crops.RESTORE_TIDY_JS, browser.scripts[-3:])   # hidden clutter shown again
        self.assertIs(browser.scripts[-1], page_scripts.RESTORE_OVERLAYS_JS)
        # the source tag for the editor: outlet and what could not be found
        self.assertEqual(entry['outlet'], 'reuters.com')
        self.assertIn('Source tag: reuters.com', text)

    def test_banners_are_hidden_for_the_capture_but_never_paywalls_or_bot_checks(self):
        browser = mock.Mock()
        browser.execute_script.side_effect = lambda script, *args: [
            {'index': 0, 'text': 'Support the Guardian. Fund independent journalism with $5 per month'},
            {'index': 1, 'text': 'Enjoy unlimited access to all of The Times. See subscription options'},
            {'index': 2, 'text': 'Please confirm that you are human'},
            {'index': 3, 'text': ''}] if script is page_scripts.LIST_OVERLAYS_JS else None
        with mock.patch.object(_time, 'sleep'):
            self.assertEqual(page_scripts.hide_overlays(browser), 2)
        hide_call = [c for c in browser.execute_script.call_args_list if c[0][0] is page_scripts.HIDE_OVERLAYS_JS][0]
        self.assertEqual(hide_call[0][1], [0, 3])  # the support banner and an empty fade, not the paywall or check

    def test_covered_by_a_bot_wall_is_not_captured(self):
        with self.assertRaises(ToolError) as raised:
            self.capture({'x': 40, 'y': 900, 'width': 720, 'height': 230},
                         covered='To continue to The Times, please confirm that you are human')
        self.assertIn('check', str(raised.exception))
        self.assertFalse(os.path.exists(os.path.join(self.tmp, 'test', 'manifest.json')))
        self.assertEqual(os.listdir(os.path.join(self.tmp, 'test', 'screenshots')) if os.path.isdir(
            os.path.join(self.tmp, 'test', 'screenshots')) else [], [])

    def test_capture_without_the_highlight_is_not_saved(self):
        with self.assertRaises(ToolError) as raised:
            self.capture({'x': 40, 'y': 900, 'width': 720, 'height': 230}, highlight=False)
        self.assertIn('did not show up', str(raised.exception))
        self.assertFalse(os.path.exists(os.path.join(self.tmp, 'test', 'manifest.json')))
        self.assertEqual(os.listdir(os.path.join(self.tmp, 'test', 'screenshots')), [])

    def test_quote_not_found(self):
        with self.assertRaises(ToolError) as raised:
            self.capture(None)
        self.assertIn('not found', str(raised.exception))
        self.assertEqual(self.manifest() if os.path.exists(os.path.join(self.tmp, 'test', 'manifest.json')) else [], [])

    def test_quotes_are_short(self):
        with self.assertRaises(ToolError):
            quote.capture_quote('https://www.reuters.com/one', 'too')
        with self.assertRaises(ToolError) as raised:
            quote.capture_quote('https://www.reuters.com/one', 'word ' * 100)
        self.assertIn('at most 400', str(raised.exception))

    def test_quote_on_a_local_file_is_refused(self):
        with self.assertRaises(ToolError):
            quote.capture_quote('file:///etc/hosts', 'localhost is here')


@unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'), 'needs ffmpeg')
class TestVideoFrames(support.SessionTest):

    def make_video(self, seconds=4):
        path = os.path.join(self.session.project_dir('videos'), '1.test clip [abc].mp4')
        import subprocess
        subprocess.run(['ffmpeg', '-v', 'error', '-y', '-f', 'lavfi', '-i', 'testsrc=duration=%d:size=320x568:rate=10' % seconds,
                        '-pix_fmt', 'yuv420p', path], check=True, timeout=60)
        return path

    def test_frames_of_a_downloaded_video(self):
        path = self.make_video()
        self.session.results['vid-1'] = {'id': 'vid-1', 'type': 'video', 'file': path}
        text, sheet = tools_frames.video_frames('vid-1', count=4)
        self.assertIn('4 frames of 1.test clip [abc].mp4 (0:04 long), at 0:00.5, 0:01.5, 0:02.5, 0:03.5', text)
        # a vertical video: tall tiles, one row for 4 frames, no empty columns
        self.assertEqual(support.jpeg_size(sheet), ('JPEG', (4 * 186, 330 + 22)))
        frames = os.listdir(os.path.join(self.tmp, 'test', 'frames', '1.test clip [abc]'))
        self.assertTrue(frames and all(f.endswith('.jpg') for f in frames))

    def test_part_of_a_video_and_limits(self):
        path = self.make_video()
        text, sheet = tools_frames.video_frames(path, count=50, start=1, end=3)
        self.assertIn('12 frames', text)  # at most 12
        with self.assertRaises(ToolError):
            tools_frames.video_frames(path, start=10)  # past the end

    def test_not_downloaded_or_outside(self):
        self.session.results['vid-2'] = {'id': 'vid-2', 'type': 'video', 'url': 'https://youtu.be/x'}
        with self.assertRaises(ToolError) as raised:
            tools_frames.video_frames('vid-2')
        self.assertIn('download', str(raised.exception))
        with self.assertRaises(ToolError):
            tools_frames.video_frames('/etc/hosts')
