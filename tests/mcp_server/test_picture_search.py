"""search_by_picture: copies checked against our picture, dated, the origin given with its reasons; Lens,
Google's links and the Wayback Machine are faked."""
import base64
import io
import json
import os
import unittest
from unittest import mock

import pytest

pytest.importorskip('mcp')
pytest.importorskip('cv2')

from mcp.server.mcpserver.exceptions import ToolError  # noqa: E402

from cuttings.mcp_server import picture_queries  # noqa: E402
from cuttings.mcp_server.tools import picture_search  # noqa: E402
from cuttings.research import wayback  # noqa: E402
from cuttings.search.pictures import lens  # noqa: E402
from tests.research.test_picture_match import scene  # noqa: E402
from tests.support import SessionTest  # noqa: E402


def data_address(picture):
    out = io.BytesIO()
    picture.convert('RGB').save(out, 'JPEG', quality=70)
    return 'data:image/jpeg;base64,' + base64.b64encode(out.getvalue()).decode()


class TestLensCards(unittest.TestCase):

    def test_card_lines(self):
        card = lens.parse_card({'link': 'https://www.google.com/goto?url=x', 'thumbnail': None,
                                'lines': ['Category:Ants - Wikimedia Commons', 'Jul 5, 2018', '·', '1,280x853',
                                          'Wikimedia Commons']})
        self.assertEqual((card['title'], card['site'], card['date'], card['width'], card['height']),
                         ('Category:Ants - Wikimedia Commons', 'Wikimedia Commons', '2018-07-05', 1280, 853))
        undated = lens.parse_card({'lines': ['Ants - Wikidata', '250x167', 'Wikidata']})
        self.assertEqual((undated['date'], undated['width'], undated['site']), (None, 250, 'Wikidata'))

    def test_address_and_tab(self):
        self.assertIn('uploadbyurl?url=https%3A%2F%2Fexample.org%2Fa.jpg', lens.by_address('https://example.org/a.jpg'))
        self.assertEqual(lens.exact_tab({'tabs': {'26': 'a', '48': 'b'}}), 'b')
        self.assertIsNone(lens.exact_tab({'tabs': {}}))

    def test_wayback_rows(self):
        self.assertEqual(wayback.parse_earliest([['timestamp', 'original'], ['20190512083000', 'https://a.example/p']]),
                         {'date': '2019-05-12', 'snapshot': 'https://web.archive.org/web/20190512083000/https://a.example/p'})
        self.assertIsNone(wayback.parse_earliest([['timestamp', 'original']]))


class TestSearchByPicture(SessionTest):

    def setUp(self):
        super().setUp()
        folder = self.session.project_dir('images')
        larger = scene(1, size=(1400, 900))
        self.ours = larger.crop((250, 150, 1150, 750))   # ours is the larger picture's middle
        self.path = os.path.join(folder, '1.ants.jpg')
        self.ours.save(self.path, 'JPEG', quality=90)
        self.session.change_manifest(lambda e: e + [
            {'type': 'image', 'id': 'img-1', 'file': self.path, 'source_url': 'https://news.example/ants.jpg',
             'sha256': 'abc'}])
        self.cards = [
            {'link': 'https://www.google.com/goto?url=1', 'title': 'Ants', 'site': 'Agence Photo', 'date': '2019-05-12',
             'width': 1400, 'height': 900, 'thumbnail': data_address(larger.resize((300, 193)))},
            {'link': 'https://www.google.com/goto?url=2', 'title': 'Ants again', 'site': 'Blog', 'date': '2024-01-03',
             'width': 900, 'height': 600, 'thumbnail': data_address(self.ours.resize((250, 167)))},
            {'link': 'https://www.google.com/goto?url=3', 'title': 'Other ants', 'site': 'Shop', 'date': '2012-01-01',
             'width': 900, 'height': 600, 'thumbnail': data_address(scene(7).resize((250, 167)))},
        ]

    archive = ({'date': '2019-05-13', 'snapshot': 'https://web.archive.org/x'}, None)

    def run_tool(self, **kwargs):
        with mock.patch.object(picture_queries, 'lens_cards', return_value=[dict(c) for c in self.cards]), \
                mock.patch.object(picture_queries.links, 'google_link',
                                  side_effect=lambda link, tool=None: ('https://agency.example/ants', '')), \
                mock.patch.object(picture_queries, 'archived', return_value=self.archive):
            return picture_search.search_by_picture('img-1', **kwargs)

    def test_copies_dates_and_origin(self):
        text = self.run_tool(story_date='2026-11-20')
        self.assertIn('2 of 3 results checked are this picture', text)       # the other ants are not counted
        self.assertIn('Earliest dated copy: Ants (Agence Photo; 2019-05-12', text)
        self.assertIn('OLDER PICTURE', text)
        self.assertIn('Ours may be cropped', text)
        self.assertEqual(text.count('Origin ('), 1)                           # one verdict
        self.assertIn('Origin (likely): Ants (Agence Photo; 2019-05-12, 1400x900) - an agency', text)
        self.assertIn('that page was first archived on 2019-05-13', text)
        self.assertIn("the picture's own address was first archived on 2019-05-13", text)
        facts = json.loads(text.split('```json\n')[1].split('\n```')[0])       # for programs
        self.assertEqual((facts['copies'], facts['origin']['kind'], facts['older_days'], facts['larger']),
                         (2, 'agency', 2749, None))
        self.assertEqual(text.count('-> https://agency.example/ants'), 1)    # one copy, listed once
        self.assertNotIn('2012-01-01', text)                                  # a lookalike never dates it
        record = [e for e in self.manifest() if e['id'] == 'img-1'][0]['picture_search']
        self.assertEqual((record['copies'], record['earliest']['address'], record['older_than_story']['days'],
                          record['origin']['address'], record['picture_archived']['date']),
                         (2, 'https://agency.example/ants', 2749, 'https://agency.example/ants', '2019-05-13'))

    def test_second_call_uses_the_cache(self):
        self.run_tool()
        first = picture_queries.cached('abc')['time']
        with mock.patch.object(picture_queries, 'lens_cards', side_effect=AssertionError('searched again')):
            text = picture_search.search_by_picture('img-1', look_up=0, archive=True)
        self.assertIn('from the last search, today', text)
        self.assertIn('first archived on 2019-05-13', text)                   # kept with the copies
        self.assertEqual(picture_queries.cached('abc')['time'], first)        # nothing new: the cache still ages

    def test_wayback_unreachable_is_said(self):
        self.archive = (None, 'the Wayback Machine could not be reached (timed out)')
        self.assertIn('Wayback Machine: the Wayback Machine could not be reached', self.run_tool())
        self.archive = (None, None)
        self.assertIn('that page has no archived copy', self.run_tool(refresh=True))

    def test_refusals(self):
        self.session.change_manifest(lambda e: e + [
            {'type': 'image', 'id': 'img-2', 'file': self.path, 'source_url': None},
            {'type': 'image', 'id': 'img-3', 'file': self.path, 'source_url': 'https://x.example/a.jpg',
             'do_not_show': ['Jane Doe']}])
        with self.assertRaisesRegex(ToolError, 'never uploaded'):
            picture_search.search_by_picture('img-2')
        with self.assertRaisesRegex(ToolError, 'do-not-show'):
            picture_search.search_by_picture('img-3')

    def test_page_not_understood_is_not_no_copies(self):
        with mock.patch.object(picture_queries.state.session, 'google_page', return_value=None):
            with self.assertRaisesRegex(ToolError, 'Nothing is concluded'):
                picture_queries.lens_cards('https://news.example/ants.jpg')


class TestArchived(unittest.TestCase):

    def test_unreachable_is_not_never_archived(self):
        down = mock.Mock(**{'images.open_url.side_effect': OSError('timed out')})
        with mock.patch.object(picture_queries.state, 'session', down):
            first, why = picture_queries.archived('https://a.example/p')
        self.assertIsNone(first)
        self.assertIn('could not be reached (timed out)', why)
        empty = mock.Mock(**{'images.open_url.return_value.read.return_value': b'[]'})
        with mock.patch.object(picture_queries.state, 'session', empty):
            self.assertEqual(picture_queries.archived('https://a.example/p'), (None, None))
