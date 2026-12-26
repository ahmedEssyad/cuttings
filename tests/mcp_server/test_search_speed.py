"""Search speed and the wait for results."""

import os
import threading
import time
import unittest
from unittest import mock

import pytest

pytest.importorskip('mcp')

from cuttings.mcp_server import config, searches  # noqa: E402
from cuttings.mcp_server.tools import search  # noqa: E402
from cuttings.search.images.client import ImageSearch  # noqa: E402
from tests.support import png_file, SessionTest  # noqa: E402


class TestSearchSpeed(SessionTest):

    def candidates(self, count):
        return [{'image_link': 'https://s%d.org/p%d.png' % (i % 7, i), 'image_format': 'png'} for i in range(count)]

    def test_fetching_stops_once_enough_pictures_are_in(self):
        fetched, lock = [], threading.Lock()

        def fetch_to_file(url, folder, **kwargs):
            number = int(url.split('/p')[-1].split('.')[0])
            with lock:
                fetched.append(number)
            time.sleep(0.05)
            os.makedirs(folder, exist_ok=True)
            return 'success', '', png_file(os.path.join(folder, 'p%d.part' % number), 40, 30)

        cache = self.session.project_dir('.cache')
        with mock.patch.object(self.session.images, 'fetch_to_file', side_effect=fetch_to_file):
            shown = searches.fetch_candidates(self.candidates(54), 6, cache)
            time.sleep(0.3)  # fetches already running finish and are cleaned up
        self.assertEqual([r['url'] for r, _ in shown], [c['image_link'] for c in self.candidates(6)])
        self.assertLess(len(fetched), 54)
        self.assertEqual(sorted(os.listdir(cache)), sorted('p%d.part' % i for i in range(6)))

    def test_a_slow_site_does_not_hold_the_others_up(self):
        def fetch_to_file(url, folder, **kwargs):
            number = int(url.split('/p')[-1].split('.')[0])
            if number == 0:
                time.sleep(4)   # the best-ranked picture is on a slow site
            os.makedirs(folder, exist_ok=True)
            return 'success', '', png_file(os.path.join(folder, 'p%d.part' % number), 40, 30)

        started = time.time()
        with mock.patch.object(self.session.images, 'fetch_to_file', side_effect=fetch_to_file):
            shown = searches.fetch_candidates(self.candidates(20), 4, self.session.project_dir('.cache'))
        self.assertLess(time.time() - started, 3)  # SEARCH_GRACE, not the slow site's 4 s
        self.assertEqual([r['url'] for r, _ in shown], [c['image_link'] for c in self.candidates(5)[1:]])

    def test_search_fetches_with_one_retry_and_keeps_thumbnails_only(self):
        seen = {}

        def fetch_to_file(url, folder, **kwargs):
            seen.update(kwargs)
            os.makedirs(folder, exist_ok=True)
            return 'success', '', png_file(os.path.join(folder, 'big.part'), 2000, 1500)

        with mock.patch.object(self.session.images, 'fetch_to_file', side_effect=fetch_to_file):
            (record, thumb), = searches.fetch_candidates(self.candidates(1), 1, self.session.project_dir('.cache'))
        self.assertEqual(seen['retries'], 1)
        self.assertEqual((record['width'], record['height']), (2000, 1500))   # the real size is reported
        self.assertLessEqual(thumb.width, config.TILE_WIDTH)

    def run_search(self, count, **options):
        def fetch_to_file(url, folder, **kwargs):
            number = int(url.split('/p')[-1].split('.')[0])
            os.makedirs(folder, exist_ok=True)
            return 'success', '', png_file(os.path.join(folder, 'p%d.part' % number), 30 + number, 20 + number,
                                           color=(number * 4 % 256, number * 9 % 256, number * 13 % 256))

        page = mock.Mock(page_source='')
        with mock.patch.object(self.session, 'open_google', return_value=page), \
                mock.patch.object(self.session.images, 'scroll_results') as scroll, \
                mock.patch.object(self.session.images, '_get_candidates', return_value=self.candidates(count)), \
                mock.patch.object(self.session.images, 'fetch_to_file', side_effect=fetch_to_file):
            return search.search_images('lake', **options), scroll

    def test_up_to_60_pictures_on_sheets_of_24(self):
        content, _ = self.run_search(130, limit=60)
        self.assertTrue(content[0].startswith('60 images'))
        self.assertIn('3 contact sheets', content[0])
        self.assertEqual(len(content), 4)

    def test_save_keeps_every_picture_shown(self):
        content, _ = self.run_search(30, limit=5, save=True)
        self.assertIn('Saved into project test:', content[0])
        self.assertEqual(content[0].count(': saved'), 5)
        self.assertEqual(len(self.manifest()), 5)

    def test_no_scrolling_when_the_page_has_nothing_more(self):
        content, scroll = self.run_search(30, limit=60)
        enough = scroll.call_args.args[1]
        self.assertTrue(enough(mock.Mock(page_source='')))   # nothing new after scrolling: stop


class TestGoogleWait(unittest.TestCase):

    def test_ready_results_end_the_wait(self):
        images = ImageSearch()
        browser = mock.Mock(page_source='', current_url='https://www.google.com/search?q=x')
        with mock.patch.object(ImageSearch, 'results_ready', staticmethod(lambda b: True)), \
                mock.patch('time.sleep') as sleep:
            self.assertTrue(images.open_search_page(browser, 'https://www.google.com/search?q=x'))
        sleep.assert_not_called()

    def test_without_a_check_the_old_wait_stays(self):
        images = ImageSearch()
        browser = mock.Mock(page_source='', current_url='https://www.google.com/search?q=x')
        with mock.patch.object(ImageSearch, 'results_ready', None), mock.patch('time.sleep') as sleep:
            images.open_search_page(browser, 'https://www.google.com/search?q=x')
        sleep.assert_called_once_with(ImageSearch.SEARCH_SETTLE)

    def test_mcp_server_sets_the_check(self):
        self.assertIs(ImageSearch.results_ready, search._results_ready)
