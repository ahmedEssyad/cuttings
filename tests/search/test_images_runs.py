"""Image runs: exit codes, threads, scrolling, one browser, other languages."""

import os
import shutil
import tempfile
import threading
import time
import unittest
from unittest import mock

from cuttings.search.images import cli, client, files as images_files
from cuttings.search.videos import cli as videos_cli, client as videos_client
from tests.search import test_images_downloads


# ---------- 6. exit codes ----------
class TestExitCodes(unittest.TestCase):

    def run_main(self, paths, **extra):
        record = test_images_downloads.arguments(keywords='cats', silent_mode=True, **extra)
        with mock.patch.object(cli, 'user_input', return_value=[record]), \
                mock.patch.object(client.ImageSearch, 'download', return_value=(paths, 0)):
            cli.main()

    def test_nothing_downloaded_exits_with_3(self):
        with self.assertRaises(SystemExit) as raised:
            self.run_main({'cats': []})
        self.assertEqual(raised.exception.code, 3)

    def test_downloads_exit_normally(self):
        self.run_main({'cats': ['/a/1.jpg']})  # no SystemExit

    def test_no_download_mode_is_not_a_failure(self):
        self.run_main({'cats': []}, no_download=True)

    def test_missing_keywords_exits_with_2(self):
        with self.assertRaises(SystemExit) as raised:
            client.ImageSearch().download_executor(test_images_downloads.arguments(silent_mode=True))
        self.assertEqual(raised.exception.code, 2)

    def test_videos_nothing_downloaded_exits_with_3(self):
        with mock.patch.object(videos_cli, 'user_input', return_value={'silent_mode': True, 'links_only': False}), \
                mock.patch.object(videos_client.VideoSearch, 'download', return_value=({'cats': []}, 0)):
            with self.assertRaises(SystemExit) as raised:
                videos_cli.main()
        self.assertEqual(raised.exception.code, 3)


# ---------- 7. parallel downloads ----------
class TestThreads(test_images_downloads.TempFolderTest):

    def test_parallel_downloads_keep_rank_order(self):
        state = {'running': 0, 'most': 0}
        lock = threading.Lock()

        def slow_urlopen(request, data=None, timeout=None):
            with lock:
                state['running'] += 1
                state['most'] = max(state['most'], state['running'])
            real_sleep(0.05 if request.full_url.endswith('img1.jpg') else 0.01)  # first image is the slowest
            with lock:
                state['running'] -= 1
            return test_images_downloads.FakeResponse()

        real_sleep = time.sleep.__wrapped__ if hasattr(time.sleep, '__wrapped__') else self.real_sleep
        with mock.patch.object(images_files, 'urlopen', side_effect=slow_urlopen):
            items, errors, paths = self.response._get_all_items(
                test_images_downloads.results_page(8), self.tmp, 'cats', 8, test_images_downloads.arguments(silent_mode=True, threads=4))
        self.assertGreater(state['most'], 1)
        self.assertEqual(self.files(), sorted('%d.img%d.jpg' % (i, i) for i in range(1, 9)))

    def real_sleep(self, seconds):
        threading.Event().wait(seconds)

    def test_failures_are_replaced_with_later_results(self):
        def urlopen(request, data=None, timeout=None):
            if request.full_url.endswith(('img2.jpg', 'img3.jpg')):
                raise test_images_downloads.http_error(404)
            return test_images_downloads.FakeResponse()

        with mock.patch.object(images_files, 'urlopen', side_effect=urlopen):
            items, errors, paths = self.response._get_all_items(
                test_images_downloads.results_page(10), self.tmp, 'cats', 4, test_images_downloads.arguments(silent_mode=True, threads=4))
        self.assertEqual(errors, 2)
        self.assertEqual(self.files(), ['1.img1.jpg', '2.img4.jpg', '3.img5.jpg', '4.img6.jpg'])


# ---------- 8. scrolling ----------
class FakeScrollBrowser(object):
    def __init__(self, height_growth=True):
        self.keys = 0
        self.height_growth = height_growth
        self.body = mock.Mock()
        self.body.send_keys.side_effect = self.press

    def press(self, key):
        self.keys += 1

    def find_element(self, by, value):
        return self.body

    def find_elements(self, by, value):
        return []

    def execute_script(self, script):
        height = 1000 + (self.keys * 100 if self.height_growth else 0)
        return [height, not self.height_growth]


class TestScrolling(unittest.TestCase):

    def setUp(self):
        patcher = mock.patch.object(time, 'sleep')
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_stops_when_enough_results(self):
        browser = FakeScrollBrowser()
        client.ImageSearch().scroll_results(browser, lambda b: b.keys >= 10)
        self.assertEqual(browser.keys, 10)

    def test_stops_at_end_of_results(self):
        browser = FakeScrollBrowser(height_growth=False)
        client.ImageSearch().scroll_results(browser)
        self.assertLess(browser.keys, 20)

    def test_stops_when_the_page_no_longer_moves(self):
        """A hidden window never reports the bottom: every video search scrolled 80 steps (25 s)."""
        browser = FakeScrollBrowser(height_growth=False)
        browser.execute_script = lambda script: [1000, False, 300]
        client.ImageSearch().scroll_results(browser, max_steps=80)
        self.assertLess(browser.keys, 20)

    def test_scrolls_at_most_max_steps(self):
        browser = FakeScrollBrowser()
        client.ImageSearch().scroll_results(browser, max_steps=80)
        self.assertEqual(browser.keys, 80)


# ---------- 9. one browser ----------
class TestSharedBrowser(unittest.TestCase):

    def test_one_chrome_window_for_all_keywords(self):
        response = client.ImageSearch()
        browser = mock.Mock()
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp)
        with mock.patch.object(response, 'start_browser', return_value=browser) as start_browser, \
                mock.patch.object(response, 'download_extended_page', return_value='') as page:
            response.download_executor(test_images_downloads.arguments(keywords='cats, dogs, birds', limit=1, silent_mode=True,
                                                 output_directory=tmp))
        self.assertEqual(start_browser.call_count, 1)
        self.assertEqual(page.call_count, 3)
        self.assertTrue(all(c[0][7] is browser for c in page.call_args_list))
        browser.quit.assert_called_once_with()

    def test_videos_one_chrome_window_for_all_keywords(self):
        videos = videos_client.VideoSearch()
        browser = mock.Mock()
        with mock.patch.object(videos.images, 'start_browser', return_value=browser) as start_browser, \
                mock.patch.object(videos, 'search', return_value=[]) as search:
            videos.download({'keywords': 'cats, dogs', 'links_only': True})
        self.assertEqual(start_browser.call_count, 1)
        self.assertEqual(search.call_count, 2)
        browser.quit.assert_called_once_with()


class TestNonEnglishKeywords(unittest.TestCase):

    def test_accented_and_arabic_keywords_are_printed(self):
        # printing these used to crash ('voiture électrique') or show \u escapes (Arabic)
        response = client.ImageSearch()
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp)
        printed = []
        with mock.patch.object(response, 'start_browser', return_value=mock.Mock()), \
                mock.patch.object(response, 'download_extended_page', return_value=''), \
                mock.patch('builtins.print', side_effect=lambda *a, **k: printed.append(' '.join(map(str, a)))):
            response.download_executor(test_images_downloads.arguments(keywords='voiture électrique, \u0633\u064a\u0627\u0631\u0629',
                                                 limit=1, output_directory=tmp, language='fr'))
        text = '\n'.join(printed)
        self.assertIn('voiture électrique', text)
        self.assertIn('\u0633\u064a\u0627\u0631\u0629', text)
        self.assertNotIn('\\u0633', text)
        self.assertTrue(os.path.isdir(os.path.join(tmp, 'voiture électrique')))
