"""Finding and capturing posts."""

import json
import os
import shutil
import tempfile
import unittest
from unittest import mock

import time

from cuttings.capture.posts import cli as posts_cli, client as posts_client
from tests.capture import test_pages


# ---------- PageCapture ----------
class TestPostSelectors(unittest.TestCase):

    def setUp(self):
        self.tool = posts_client.PageCapture()

    def test_known_sites(self):
        self.assertEqual(self.tool.post_selector('https://x.com/nvidia/status/1'), 'article[data-testid="tweet"], article')
        self.assertEqual(self.tool.post_selector('https://twitter.com/nvidia/status/1'), 'article[data-testid="tweet"], article')
        self.assertIn('div[role="article"]', self.tool.post_selector('https://www.facebook.com/NVIDIA/posts/1'))
        self.assertIn('shreddit-post', self.tool.post_selector('https://old.reddit.com/r/nvidia/comments/x/y/'))
        self.assertIsNotNone(self.tool.post_selector('https://www.instagram.com/p/abc/'))
        self.assertIsNotNone(self.tool.post_selector('https://www.threads.com/@nvidia/post/abc'))
        self.assertIsNotNone(self.tool.post_selector('https://bsky.app/profile/x/post/y'))

    def test_unknown_site_and_lookalike_host(self):
        self.assertIsNone(self.tool.post_selector('https://www.bbc.com/news'))
        self.assertIsNone(self.tool.post_selector('https://notx.com/a'))  # not x.com

    def test_read_urls(self):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp)
        path = os.path.join(tmp, 'links.txt')
        with open(path, 'w') as f:
            f.write('# my posts\nx.com/nvidia/status/1\n\nhttps://www.reddit.com/r/a/comments/b/c/\n')
        urls = self.tool.read_urls({'urls': ['bbc.com/news'], 'urls_file': path})
        self.assertEqual(urls, ['https://bbc.com/news', 'https://x.com/nvidia/status/1',
                                'https://www.reddit.com/r/a/comments/b/c/'])

    def test_file_name(self):
        name = self.tool.file_name(3, 'https://www.x.com/nvidia/status/1', 'NVIDIA on X: "big news" / X')
        self.assertEqual(name, '3.x.com - NVIDIA on X_ _big news_ _ X.png')
        long_name = self.tool.file_name(1, 'https://example.com/a', 'word ' * 100)
        self.assertLessEqual(len(long_name.encode('utf-8')), 150)


class TestCapture(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp)
        self.tool = posts_client.PageCapture()
        self.arguments = dict((name, None) for name in posts_cli.args_list)
        self.arguments.update(wait=1, padding=16)
        patcher = mock.patch.object(time, 'sleep')
        patcher.start()
        self.addCleanup(patcher.stop)
        patcher = mock.patch.object(time, 'sleep')
        patcher.start()
        self.addCleanup(patcher.stop)

    def capture(self, browser, url='https://x.com/nvidia/status/1'):
        self.tool.browser = browser
        return self.tool.capture(url, self.tmp, 1, self.arguments)

    def test_post_is_cropped(self):
        browser = test_pages.FakePageBrowser(post_clip={'x': 184, 'y': 40, 'width': 630, 'height': 734}, title='NVIDIA on X')
        status, message, path = self.capture(browser)
        self.assertEqual(status, 'saved')
        self.assertIn('Saved Post', message)
        self.assertEqual(browser.saved_clip['height'], 734)
        self.assertEqual(os.path.basename(path), '1.x.com - NVIDIA on X.png')

    def test_post_not_found_saves_whole_page_with_login_hint(self):
        with mock.patch.object(time, 'time', side_effect=[0, 0.5, 2, 3, 4]):
            status, message, path = self.capture(test_pages.FakePageBrowser(post_clip=None))
        self.assertEqual(status, 'saved')
        self.assertIn('Saved Page', message)
        self.assertIn('log in', message)

    def test_full_page_option(self):
        self.arguments['full_page'] = True
        browser = test_pages.FakePageBrowser(post_clip={'x': 0, 'y': 0, 'width': 600, 'height': 600})
        status, message, path = self.capture(browser)
        self.assertIn('Saved Page', message)
        self.assertEqual(browser.saved_clip['height'], 3000)

    def test_login_prompt_is_not_saved(self):
        status, message, path = self.capture(test_pages.FakePageBrowser(login_overlay=True), 'https://www.facebook.com/NVIDIA')
        self.assertEqual(status, 'login_required')
        self.assertIsNone(path)
        self.assertEqual(os.listdir(self.tmp), [])

    def test_missing_page_is_not_saved(self):
        status, message, path = self.capture(test_pages.FakePageBrowser(status=404))
        self.assertEqual(status, 'blocked')
        self.assertIn('HTTP 404', message)


class TestWebScreenshotRun(unittest.TestCase):

    def test_numbering_index_and_crash_recovery(self):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp)
        open(os.path.join(tmp, '4.old.png'), 'w').close()
        tool = posts_client.PageCapture()
        outcomes = [Exception('chrome not reachable'),
                    ('saved', 'Saved Post', os.path.join(tmp, '5.a.png')),
                    ('login_required', 'Not saved: login', None)]
        browsers = [mock.Mock(), mock.Mock()]
        with mock.patch.object(tool, 'start_browser', side_effect=browsers) as start_browser, \
                mock.patch.object(tool, 'capture', side_effect=outcomes) as capture:
            saved, errors = tool.download({'urls': ['x.com/a/status/1', 'facebook.com/b'],
                                           'output_directory': tmp, 'silent_mode': True})
        self.assertEqual(start_browser.call_count, 2)  # restarted after the crash
        self.assertEqual(capture.call_args_list[1][0][2], 5)  # numbering continues after 4.old.png
        self.assertEqual((len(saved), errors), (1, 1))
        with open(os.path.join(tmp, 'screenshots.json')) as f:
            self.assertEqual([e['status'] for e in json.load(f)], ['saved', 'login_required'])
        browsers[1].quit.assert_called_once_with()

    def test_nothing_saved_exits_with_3(self):
        with mock.patch.object(posts_cli, 'user_input', return_value={'silent_mode': True}), \
                mock.patch.object(posts_client.PageCapture, 'download', return_value=([], 1)):
            with self.assertRaises(SystemExit) as raised:
                posts_cli.main()
        self.assertEqual(raised.exception.code, 3)
