"""The ways sites write a day."""

import unittest

from cuttings.capture.posts.client import PageCapture


class TestPostDays(unittest.TestCase):

    def test_ways_sites_write_a_day(self):
        forms = PageCapture.day_forms('2026-11-09')
        for form in ('9 Nov', 'Nov 9', 'Nov 9, 2026', '9 Nov 2026', '9 November', 'November 9, 2026'):
            self.assertIn(form, forms)
        self.assertEqual(PageCapture.day_forms(None), [])
