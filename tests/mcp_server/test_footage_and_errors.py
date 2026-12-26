"""People footage, errors that say why, quick cross-checks, edit sizes, products."""

import unittest
from unittest import mock

import pytest

from mcp.server.mcpserver.exceptions import ToolError

pytest.importorskip('mcp')

from cuttings.mcp_server import app, footage_search, links, profiles, searches, state  # noqa: E402
from cuttings.mcp_server.tools import cross_check, download, footage, pages, profile  # noqa: E402
from cuttings.media import sizes  # noqa: E402
from cuttings.research import asset_evidence, story_footage, wiki  # noqa: E402
from tests.support import SessionTest  # noqa: E402


class TestPeopleFootage(SessionTest):

    def test_names_and_groups(self):
        for name in ('Tim Cook', 'Lip-Bu Tan', 'Ursula von der Leyen'):
            self.assertTrue(story_footage.is_name(name), name)
        for group in ('shoppers', 'Apple Store customers', 'fans', 'flood victims in Valencia'):
            self.assertFalse(story_footage.is_name(group), group)
        phrases = story_footage.group_queries(['shoppers', 'Real Madrid fans'], 'Real Madrid')
        self.assertIn('shoppers Real Madrid', phrases)
        self.assertIn('Real Madrid fans', phrases)            # not "Real Madrid fans Real Madrid"
        self.assertNotIn('shoppers interview', phrases)     # finds job-interview tutorials
        self.assertEqual([story_footage.group_head(g) for g in ('Apple Store customers', 'flood victims in Valencia',
                                                        'supporters du Real Madrid')], ['customers', 'victims', 'supporters'])
        self.assertEqual(phrases[:2], ['shoppers Real Madrid', 'Real Madrid fans'])

    def test_tutorials_and_titles_off_the_subject_are_left_out(self):
        rows = [{'id': 'vid-1', 'url': 'https://www.youtube.com/watch?v=a1', 'title': 'Apple Store Interview Questions and Answers'},
                {'id': 'vid-2', 'url': 'https://www.youtube.com/watch?v=a2', 'title': 'Personal Shopper Interview Tips'},
                {'id': 'vid-3', 'url': 'https://www.youtube.com/watch?v=a3', 'title': 'Morning radio talk show full episode'},
                {'id': 'vid-4', 'url': 'https://www.youtube.com/watch?v=a4', 'title': 'Shoppers line up for the new iPhone at the Apple Store'},
                {'id': 'vid-5', 'url': 'https://www.youtube.com/watch?v=a5', 'title': 'Samsung store customers react to Galaxy prices'}]
        profiles.save_profile({'entities': [{'name': 'Apple', 'aliases': [], 'products': ['iPhone']},
                                               {'name': 'Samsung Electronics', 'aliases': ['Samsung', 'Galaxy']}]})
        google = mock.patch.object(searches, 'video_records', return_value=(rows[:3], 3))
        youtube = mock.patch.object(searches, 'youtube_records', return_value=rows[3:])
        with google as g, youtube as y, mock.patch.object(links, 'look_up_links', return_value=None), \
                mock.patch.object(searches, 'video_content', side_effect=lambda kept, job, header, notes: [header, kept]):
            header, kept = footage.find_people_footage(who='shoppers, Apple Store customers, Samsung store customers',
                                                          subject='Apple')
        self.assertEqual([r['id'] for r in kept], ['vid-4', 'vid-5'])
        self.assertIn('3 left out: how-tos, job interviews', header)
        self.assertEqual(g.call_count, footage_search.GOOGLE_FOOTAGE_SEARCHES)   # the rest went to YouTube
        self.assertGreaterEqual(y.call_count, 1)
        self.assertNotIn("'shoppers interview'", header)


class TestErrorsSayWhy(SessionTest):

    def test_an_unexpected_error_names_itself(self):
        def broken():
            raise TypeError('Object of type bool is not JSON serializable')
        with self.assertRaises(ToolError) as caught:
            app._explained(broken)()
        self.assertIn('TypeError: Object of type bool is not JSON serializable', str(caught.exception))
        self.assertIn('broken failed with an internal error', str(caught.exception))

    def test_numpy_values_from_frame_analysis_are_saved(self):
        """cut_clip's overlay record held a numpy bool: the manifest write failed after the clip was saved."""
        import numpy
        state.session.add_to_manifest({'type': 'clip', 'file': 'x.mp4', 'overlays': [
            {'in_clip': numpy.bool_(True), 'box': (numpy.float32(0.5), 0.1, 0.2, 0.1)}]})
        saved = self.manifest()[0]['overlays'][0]
        self.assertIs(saved['in_clip'], True)
        self.assertEqual(saved['box'][0], 0.5)


class TestCrossCheckWhenLookupsPause(SessionTest):

    def test_direct_addresses_first_and_one_refused_lookup_stops_the_rest(self):
        records = [{'id': 'news-%d' % i, 'source': 'Outlet %d' % i,
                    'link': 'https://www.google.com/goto?url=x%d' % i} for i in range(6)]
        records.insert(3, {'id': 'news-direct', 'source': 'Direct Daily', 'link': 'https://example.org/story'})
        tried = []

        def read(record_id):
            tried.append(record_id)
            if record_id == 'news-direct':
                state.session.articles['https://example.org/story'] = ('t', 'Shipments fell 19% in the quarter.')
                return 'Status: ok'
            raise ToolError('Could not open https://www.google.com/goto?url=x: where this Google link goes '
                                       'could not be looked up now (lookups pause for 15 minutes, until 21:30).')
        with mock.patch.object(searches, 'news_records', return_value=records), \
                mock.patch.object(pages, 'read_article', side_effect=read):
            lines = cross_check._cross_check(None, 'smartphone shipments', None, 6, None)
        self.assertEqual(tried, ['news-direct', 'news-0'])   # the direct one first, then one lookup only
        text = '\n'.join(lines)
        self.assertIn('read 1 articles (Direct Daily)', text)
        self.assertIn('Not read, 6 outlets whose address is a Google link', text)
        self.assertIn('until 21:30', text)


class TestEditSize(SessionTest):

    def test_download_height_follows_the_edit(self):
        self.assertEqual(download._wanted_height(720), (720, ''))
        height, why = download._wanted_height(None)
        self.assertEqual(height, 1080)
        self.assertIn('edit_size', why)
        profile.profile(action='set', edit_size='1920x1200')
        self.assertEqual(download._wanted_height(None)[0], 2160)
        profile.profile(action='set', edit_size='1920x1080')
        self.assertEqual(download._wanted_height(None)[0], 1440)
        self.assertIn('Edit size: 1920x1080', profile.profile())
        with self.assertRaises(ToolError):
            profile.profile(action='set', edit_size='big')
        self.assertTrue(download.same_shape('16:10', '1920x1200'))
        self.assertFalse(download.same_shape('9:16', '1920x1200'))

    def test_the_advice_names_a_larger_size_than_the_file(self):
        text = sizes.size_warning(1728, 1080, (16, 10), '1920x1200', have=1080)
        self.assertIn('max_height=1440 (this file is 1080p', text)
        self.assertEqual(sizes.source_height_for((1080, 1920)), 2160)


class TestProductsAndResellers(unittest.TestCase):

    def entities(self):
        return [{'name': 'Apple', 'aliases': ['Apple Inc.'], 'products': ['iPhone', 'HomePod']},
                {'name': 'Samsung Electronics', 'aliases': ['Samsung', 'Galaxy']}]

    def test_wikidata_products_are_the_named_ones(self):
        data = {'entities': {'Q2766': {'labels': {'en': {'value': 'iPhone'}}},
                             'Q22645': {'labels': {'en': {'value': 'smartphone'}}},
                             'Q14094': {'labels': {'en': {'value': 'software'}}}}}
        self.assertEqual(wiki.product_names(['Q2766', 'Q22645', 'Q14094'], data), ['iPhone'])
        entity = {'claims': {'P1056': [{'rank': 'normal', 'mainsnak': {'datavalue': {'value': {'id': 'Q2766'}}}}]}}
        self.assertEqual(wiki.product_ids(entity), ['Q2766'])

    def test_a_product_in_the_title_and_a_shop_sign_in_the_picture_is_unsure(self):
        """Vietnamese iPhone launch clips: TOPZONE (an Apple reseller) on the signs."""
        apple, entities = self.entities()[0], self.entities()
        title = 'Crowds line up to receive iPhone 18 Pro'
        signals = {'metadata': asset_evidence.found_in(title, entities), 'picture_text': {}, 'marks': {'TOPZONE': 3},
                   'clear_marks': ['TOPZONE'], 'official': [], 'logo': {}, 'products': {'Apple': ['iPhone']}}
        v = asset_evidence.judge(apple, entities, signals)
        self.assertEqual((v['shows'], v['specificity'], v['confidence']), (None, 'related', 'unsure'))
        self.assertTrue(any('a retailer, partner' in r for r in v['reasons']))
        signals.update(picture_text={'Apple': 1})       # "iPhone" read once, TOPZONE three times
        v = asset_evidence.judge(apple, entities, signals)
        self.assertEqual((v['shows'], v['confidence']), (None, 'unsure'))
        # a page that only names the company and clearly shows another brand stays no
        signals = {'metadata': {'Apple': 1}, 'marks': {'TOPZONE': 3}, 'clear_marks': ['TOPZONE'], 'official': [], 'logo': {}}
        self.assertEqual(asset_evidence.judge(apple, entities, signals)['shows'], False)

    def test_its_own_product_in_the_picture_counts_as_seen(self):
        entities = self.entities()
        self.assertEqual(asset_evidence.found_in_picture('HomePod', entities), {'Apple': 1})
        self.assertEqual(asset_evidence.other_marks('HOMEPOD on sale', entities), {})
