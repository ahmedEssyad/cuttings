"""Google's web results for one site and a period: dates in Arabic, French and English, the site, the snippet."""

import datetime
import unittest

from cuttings.search import web_results


class TestWebResults(unittest.TestCase):

    def test_an_arabic_result(self):
        row = {'link': 'https://www.google.com/goto?url=X', 'title': 'قذف المُحصَّنات وضرورة القفل الخامس | أقلام',
               'cite': 'https://aqlame.com › node',
               'text': 'قذف المُحصَّنات وضرورة القفل الخامس | أقلام\n\naqlame\nhttps://aqlame.com › node\n'
                       '10\u200f/02\u200f/2026 — ... المادة 99 لإجراء أي مراجعة دستورية'}
        record = web_results.parse(row)
        self.assertEqual((record['site'], record['source'], record['published']),
                         ('aqlame.com', 'aqlame', '2026-02-10 00:00 UTC'))
        self.assertEqual(record['snippet'], '... المادة 99 لإجراء أي مراجعة دستورية')

    def test_french_and_english_dates(self):
        self.assertEqual(web_results.written_date('T\nCridem\nwww.cridem.org › x\n9 déc. 2026 — Le texte'), '2026-12-09')
        self.assertEqual(web_results.written_date('T\nRFI\nhttps://rfi.fr\nDec 9, 2026 — snippet'), '2026-12-09')
        self.assertIsNone(web_results.written_date('T\nno date here'))

    def test_the_search_address(self):
        url = web_results.search_url('"المادة 99"', 'aqlame.com', datetime.date(2026, 1, 1), datetime.date(2026, 12, 19))
        self.assertIn('q=site%3Aaqlame.com%20%22', url)
        self.assertIn('tbs=cdr:1,cd_min:1/1/2026,cd_max:12/19/2026', url)
        self.assertNotIn('tbm=', url)                     # the web results, not the News tab
