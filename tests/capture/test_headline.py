"""Headline helpers."""

import unittest

import pytest

pytest.importorskip('mcp')

from cuttings.capture import headline  # noqa: E402


class TestHeadlineHelpers(unittest.TestCase):

    def test_text(self):
        self.assertEqual(headline.nice_date('2026-11-24T08:18:00Z'), '24 Nov 2026')
        self.assertEqual(headline.nice_date('Tue 24 Nov'), 'Tue 24 Nov')
        self.assertEqual(headline.clean_byline('Shikhar Gupta @IN/SHIKHARGPT', '', ''), 'Shikhar Gupta')
        self.assertEqual(headline.clean_byline('Jane Roe | 24 Nov 2026', '24 Nov 2026', ''), 'Jane Roe')
        self.assertEqual(headline.clean_byline('', '', 'Jane Roe'), 'By Jane Roe')
        self.assertEqual(headline.clean_byline('', '', 'https://www.facebook.com/x'), '')
        self.assertLess(headline.luminance('rgb(18, 18, 18)'), 0.1)
        self.assertGreater(headline.luminance('rgba(255, 255, 255, 1)'), 0.9)

    def test_card_uses_the_words_escaped_and_both_directions(self):
        page = headline.card_html('CNBC', '24 Nov 2026', 'Shares <b>jump</b> & "fall"', 'By A', 'cnbc.com', 'dark')
        self.assertIn('Shares &lt;b&gt;jump&lt;/b&gt; &amp; &quot;fall&quot;', page)
        self.assertIn('#121212', page)
        self.assertIn('<bdi>CNBC</bdi> · <bdi>24 Nov 2026</bdi>', page)   # each part isolated: Arabic site names
        page = headline.card_html('<x>', '22 Oct 2026', 'h', '', 'aawsat.com')
        self.assertIn('<bdi>&lt;x&gt;</bdi>', page)                          # still escaped
        self.assertIn('dir="auto"', page)  # Arabic or Hebrew headlines read right to left
