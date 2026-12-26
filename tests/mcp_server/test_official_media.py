"""official_media, brand_palette and who holds a role now."""

import json
import os
import unittest
from unittest import mock

import pytest

from PIL import Image as PILImage

pytest.importorskip('mcp')

from cuttings.mcp_server import current_people, profiles  # noqa: E402
from cuttings.mcp_server import brand_sites, state  # noqa: E402
from cuttings.mcp_server.tools import official, palette, search  # noqa: E402
from cuttings.research import wiki  # noqa: E402
from tests.research import test_evidence  # noqa: E402
from tests.support import SessionTest  # noqa: E402


class TestOfficialMediaAndPalette(SessionTest):

    def setUp(self):
        SessionTest.setUp(self)
        with open(os.path.join(self.session.project_dir(), 'profile.json'), 'w') as f:
            json.dump({'entities': [dict(test_evidence.INTEL, youtube_channels=['UCk7'], wikidata='Q248')]}, f)

    def test_official_channel_videos_are_marked(self):
        entries = [{'id': 'aaaaaaaaaaa', 'title': 'Intel Q3 2026 earnings', 'duration': 120}]
        with mock.patch.object(official, 'channel_videos', return_value=('Intel', entries)), \
                mock.patch.object(self.session.images, 'open_url', side_effect=OSError('offline')):
            content = official.official_media('Intel', query='earnings', kind='videos')
        self.assertIn('(official)', content[0])
        record = next(r for r in self.session.results.values() if r.get('type') == 'video')
        self.assertEqual(record['official'], 'Intel')
        self.assertIn('official channel', record['license_hint'])

    def test_palette_from_the_logo_saved_in_the_profile(self):
        logos = self.session.project_dir('logos')
        png = os.path.join(logos, 'Intel logo.png')
        PILImage.new('RGBA', (40, 40), (0, 104, 181, 255)).save(png)
        with open(os.path.join(logos, 'Intel logo.svg'), 'w') as f:
            f.write('<svg fill="#0068b5"/>')
        self.session.change_manifest(lambda e: e + [{'type': 'logo', 'file': png, 'title': 'Intel logo', 'wikidata': 'Q248'}])
        stated = [{'hex': '#0068b5', 'source': 'site: theme-color', 'uses': None},
                  {'hex': '#04c7fd', 'source': 'site: style variable --accent', 'uses': 7},
                  {'hex': '#ffffff', 'source': 'site: web app background color', 'uses': None}]
        with mock.patch.object(brand_sites, 'colours', return_value=(stated, '')) as site:
            content = palette.brand_palette('Intel')
        site.assert_called_once_with('intel.com')
        self.assertIn('#0068b5', content[0])
        self.assertIn('intel.com: style variable --accent', content[0])
        entity = profiles.read_profile()['entities'][0]
        self.assertEqual(entity['palette'][0]['hex'], '#0068b5')
        full = entity['palette_full']
        self.assertEqual((full['primary'], full['secondary'], full['neutrals']['light']), ('#0068b5', ['#04c7fd'], '#ffffff'))
        self.assertEqual(sorted(full['on_dark']), ['accent', 'alarm', 'ink', 'muted', 'shade'])
        self.assertEqual((full['on_dark']['accent']['hex'], full['on_dark']['accent']['from']), ('#0068b5', 'own'))
        self.assertEqual(full['on_light']['shade'], {'hex': '#ffffff', 'from': 'own'})
        data = state.current_call.data
        self.assertEqual(data['palette']['primary']['hex'], '#0068b5')
        saved = json.load(open(os.path.join(self.session.project_dir('data'), 'Intel palette.json')))
        self.assertEqual(saved['palette']['scale']['500'], full['scale']['500'])
        self.assertTrue(os.path.isfile(saved['picture']))

    def test_site_left_out_when_asked(self):
        logos = self.session.project_dir('logos')
        png = os.path.join(logos, 'Intel logo.png')
        PILImage.new('RGBA', (40, 40), (0, 104, 181, 255)).save(png)
        self.session.change_manifest(lambda e: e + [{'type': 'logo', 'file': png, 'title': 'Intel logo', 'wikidata': 'Q248'}])
        with mock.patch.object(brand_sites, 'colours') as site:
            palette.brand_palette('Intel', site=False)
        site.assert_not_called()


class TestPeople(unittest.TestCase):

    def test_leaders_with_dates_and_who_is_current(self):
        def claim(person, start=None, end=None):
            qualifiers = {}
            if start:
                qualifiers['P580'] = [{'datavalue': {'value': {'time': '+%sT00:00:00Z' % start}}}]
            if end:
                qualifiers['P582'] = [{'datavalue': {'value': {'time': '+%sT00:00:00Z' % end}}}]
            return {'rank': 'normal', 'mainsnak': {'datavalue': {'value': {'id': person}}}, 'qualifiers': qualifiers}
        entity = {'claims': {'P169': [claim('Q1', '2021-02-15', '2024-12-01'), claim('Q2', '2025-03-18')],
                             'P286': [claim('Q3', '2024-07-01')]}}
        found = wiki.people(entity)
        names = {'entities': {'Q1': {'labels': {'en': {'value': 'Pat Gelsinger'}}},
                              'Q2': {'labels': {'en': {'value': 'Lip-Bu Tan'}}},
                              'Q3': {'labels': {'en': {'value': 'A Coach'}}}}}
        people = wiki.name_people(found, names)
        current = {p['name']: p['current'] for p in people}
        self.assertEqual(current, {'Pat Gelsinger': False, 'Lip-Bu Tan': True, 'A Coach': True})
        self.assertEqual(current_people.people_order(people)[0]['name'], 'Lip-Bu Tan')
        self.assertIn('former', current_people.person_text(people[0]))
        # named only from words: the address, the title
        self.assertEqual([p['name'] for p in current_people.people_named('newsroom intel com pat gelsinger keynote', people)],
                         ['Pat Gelsinger'])
        self.assertEqual([p['name'] for p in current_people.people_named('gelsinger headshot', people)], ['Pat Gelsinger'])


class TestOfficialPeoplePictures(SessionTest):

    def test_unnamed_pictures_are_flagged_when_the_search_is_about_a_person(self):
        with open(os.path.join(self.session.project_dir(), 'profile.json'), 'w') as f:
            json.dump({'entities': [dict(test_evidence.INTEL, people=[{'name': 'Pat Gelsinger', 'role': 'chief executive officer',
                                                          'start': '2021-02-15', 'end': '2024-12-01', 'current': False}])]}, f)

        def fake_search(query, limit=12):
            for i, url in enumerate(['https://www.intel.com/img/pat-gelsinger.jpg', 'https://www.intel.com/img/x93.jpg'], 1):
                self.session.results['img-%d' % i] = {'id': 'img-%d' % i, 'type': 'image', 'url': url, 'page': '',
                                                      'title': '', 'query': query}
            return ['2 images for %r (contact sheet below):\nimg-1  1x1 jpg  intel.com  \nimg-2  1x1 jpg  intel.com  ' % query]

        with mock.patch.object(search, 'search_images', side_effect=fake_search), \
                mock.patch.object(current_people, 'current_people', return_value=[]):   # nothing newer found
            text = official.official_media('Intel', query='CEO')[0]
        self.assertIn('Pat Gelsinger (chief executive officer, 2021-02-15 to 2024-12-01, former)', text)
        self.assertIn('NO NAME', text.split('img-2')[1])
        self.assertIn('can be out of date', text)
        self.assertEqual(self.session.results['img-1']['people'], ['Pat Gelsinger'])


class TestChannelTitles(unittest.TestCase):

    def test_only_titles_with_the_words(self):
        entries = [{'id': '1', 'title': 'Life at Intel'}, {'id': '2', 'title': 'Intel Q3 Earnings Webcast'},
                   {'id': '3', 'title': 'McLaren x Intel'}, {'id': '4', 'title': 'Conversations with CEO Pat Gelsinger'},
                   {'id': '5', 'title': 'Keynotes 2026: the CEO on earnings'}]
        self.assertEqual([e['id'] for e in official._title_matches(entries, 'CEO earnings')], ['5', '2', '4'])
        self.assertEqual([e['id'] for e in official._title_matches(entries, 'keynote')], ['5'])
