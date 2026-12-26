"""Wikidata facts and brand colours."""

import os
import shutil
import tempfile
import unittest

import pytest

from PIL import Image as PILImage, ImageDraw

pytest.importorskip('mcp')

from cuttings.media import brand_colours  # noqa: E402
from cuttings.research import wiki  # noqa: E402


# ------------------------------------------------------------------ Wikidata, colours, health, orphans
class TestWikidataFacts(unittest.TestCase):

    def test_sites_channel_tickers_colours(self):
        entity = {'id': 'Q248', 'labels': {'en': {'value': 'Intel'}},
                  'aliases': {'en': [{'value': 'Intel Corporation'}, {'value': 'INTC'}]},
                  'claims': {'P856': [{'rank': 'normal', 'mainsnak': {'datavalue': {'value': 'https://www.intel.com/'}}}],
                             'P2397': [{'rank': 'normal', 'mainsnak': {'datavalue': {'value': 'UCk7'}}}],
                             'P414': [{'rank': 'normal', 'mainsnak': {}, 'qualifiers': {'P249': [{'datavalue': {'value': 'INTC'}}]}}],
                             'P465': [{'rank': 'normal', 'mainsnak': {'datavalue': {'value': '0068B5'}}},
                                      {'rank': 'deprecated', 'mainsnak': {'datavalue': {'value': '000000'}}}]}}
        facts = wiki.entity_facts(entity)
        self.assertEqual((facts['name'], facts['domains'], facts['youtube_channels'], facts['tickers'], facts['colours']),
                         ('Intel', ['intel.com'], ['UCk7'], ['INTC'], ['#0068b5']))
        self.assertIn('Intel Corporation', facts['aliases'])


class TestColours(unittest.TestCase):

    def test_svg_colours_ranked_by_how_much_of_the_logo_they_cover(self):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp)
        png = os.path.join(tmp, 'l.png')
        picture = PILImage.new('RGBA', (100, 100), (0, 0, 0, 0))
        draw = ImageDraw.Draw(picture)
        draw.rectangle([0, 0, 79, 99], fill=(0, 104, 181, 255))
        draw.rectangle([80, 0, 99, 99], fill=(4, 199, 253, 255))
        picture.save(png)
        svg = os.path.join(tmp, 'l.svg')
        with open(svg, 'w') as f:
            f.write('<svg><path fill="#0068B5"/><path style="fill:#04c7fd"/><path fill="#fff"/></svg>')
        found = brand_colours.logo_colours(png, svg)
        self.assertEqual([h for h, _ in found], ['#0068b5', '#04c7fd'])
        self.assertAlmostEqual(found[0][1], 0.8, places=2)
        self.assertEqual(brand_colours.text_colour('#0068b5'), 'white')
        self.assertEqual(brand_colours.text_colour('#04c7fd'), 'black')
        self.assertEqual(brand_colours.svg_colours('fill="#abc"'), ['#aabbcc'])
