"""Offline tests for the scoring of the browser-modes benchmark (benchmarks/): a wrong measure would give confident
but wrong conclusions."""

import os
import shutil
import tempfile
import unittest

import pytest

pytest.importorskip('mcp')
from PIL import Image as PILImage, ImageDraw  # noqa: E402

from benchmarks import mode_report, mode_suites  # noqa: E402


class TestScoring(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp)

    def picture(self, name, color='white', stripes=False, size=(1280, 3000)):
        image = PILImage.new('RGB', size, color)
        if stripes:
            draw = ImageDraw.Draw(image)
            for y in range(0, size[1], 40):
                draw.rectangle([0, y, size[0], y + 20], fill='black')
        path = os.path.join(self.tmp, name)
        image.save(path)
        return path

    def test_blank_screenshots_have_no_detail(self):
        self.assertLess(mode_suites.detail(self.picture('blank.png')), 1)
        self.assertGreater(mode_suites.detail(self.picture('page.png', stripes=True)), 50)

    def test_difference(self):
        a = self.picture('a.png', stripes=True)
        self.assertEqual(mode_suites.difference(a, self.picture('b.png', stripes=True)), 0)
        self.assertGreater(mode_suites.difference(a, self.picture('c.png')), 50)

    def test_yellow_highlight_count(self):
        self.assertEqual(mode_suites.yellow(self.picture('w.png', size=(50, 50))), 0)
        self.assertEqual(mode_suites.yellow(self.picture('y.png', color=(255, 224, 102), size=(50, 50))), 2500)

    def test_summary(self):
        self.assertEqual(mode_report.summary([]), '-')
        self.assertEqual(mode_report.summary([None, 4]), '4')
        self.assertEqual(mode_report.summary([3, 1, 2]), '2 (1-3)')

    def test_report_from_results(self):
        shot = self.picture('v1.png', stripes=True)
        rows = [{'suite': 'start', 'mode': 'visible', 'rep': 1, 'start_s': 1.5, 'frontmost_after': 'Google Chrome'},
                {'suite': 'start', 'mode': 'headless-honest', 'rep': 1, 'start_s': 1.2, 'frontmost_after': 'Finder'},
                {'suite': 'rendering', 'mode': 'visible', 'page': 'article', 'rep': 1, 'visibility': 'visible',
                 'lazy_images': [16, 16], 'page_height': 19325, 'seconds': 11, 'detail': 25, 'shot': shot,
                 'quote_highlighted': True, 'frontmost_after': 'Google Chrome'},
                {'suite': 'rendering', 'mode': 'headless-honest', 'page': 'article', 'rep': 1, 'visibility': 'visible',
                 'lazy_images': [8, 16], 'page_height': 19329, 'seconds': 12, 'detail': 25, 'shot': shot,
                 'quote_highlighted': True, 'frontmost_after': 'Finder'},
                {'suite': 'google', 'mode': 'visible', 'round': 1, 'query': 'q', 'result': 87, 'seconds': 5},
                {'suite': 'google', 'mode': 'headless-honest', 'round': 1, 'query': 'q', 'result': 'CAPTCHA'},
                {'suite': 'google', 'mode': 'visible', 'round': 2, 'query': 'q',
                 'result': 'not run (stopped after a CAPTCHA)'}]
        env = {'date': 'd', 'os': 'o', 'chrome': 'c'}
        text = open(mode_report.report(rows, env, self.tmp)).read()
        self.assertIn('| visible | 1.5 | 1 of 1 | 1 of 1 |', text)
        self.assertIn('| headless-honest | 1.2 | 0 of 1 | 0 of 1 |', text)
        self.assertIn('| headless-honest | article | 0 | 1 of 1 | 50% | 19329 | 12 | 25 | 0 | quote highlighted 1 of 1 |', text)
        self.assertIn('| visible | 1 of 2 searches (median 87 images) | 0 | 1 |', text)
        self.assertIn('| headless-honest | 0 of 1 searches (median - images) | 1 | 0 |', text)


if __name__ == '__main__':
    unittest.main()
