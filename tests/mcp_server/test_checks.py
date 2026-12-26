"""profile, check_assets, claims, data_pack."""

import datetime
import json
import os
from unittest import mock

import pytest

from mcp.server.mcpserver.exceptions import ToolError

pytest.importorskip('mcp')

from cuttings.mcp_server import browsing, claim_sources, profiles  # noqa: E402
from cuttings.mcp_server.tools import check_assets, claims as tools_claims, data_pack, profile  # noqa: E402
from cuttings.research import ocr  # noqa: E402
from tests.research import test_claims, test_evidence  # noqa: E402
from tests.support import png_file, SessionTest  # noqa: E402


# ------------------------------------------------------------------ the tools
class TestProfileTool(SessionTest):

    def test_add_entity_from_wikidata_and_settings(self):
        entity = {'id': 'Q248', 'labels': {'en': {'value': 'Intel'}}, 'aliases': {'en': [{'value': 'Intel Corp.'}]},
                  'claims': {'P856': [{'rank': 'normal', 'mainsnak': {'datavalue': {'value': 'https://www.intel.com/'}}}]}}

        def fetch(url, limit=None):
            return {'search': [{'id': 'Q248', 'label': 'Intel'}]} if 'wbsearchentities' in url else {'entities': {'Q248': entity}}

        with mock.patch.object(browsing, 'fetch_json', side_effect=fetch):
            text = profile.profile('add_entity', name='Intel', aliases=['إنتل'])
        self.assertIn('Q248', text)
        saved = profiles.read_profile()['entities'][0]
        self.assertEqual(saved['domains'], ['intel.com'])
        self.assertIn('إنتل', saved['aliases'])
        profile.profile('set', want='exact', exact_terms=['Q3 2026'])
        self.assertEqual(profiles.read_profile()['want'], 'exact')
        with self.assertRaises(ToolError):
            profile.profile('set', want='very')


class TestCheckAssetsTool(SessionTest):

    def setUp(self):
        SessionTest.setUp(self)
        images = self.session.project_dir('images')
        self.card = png_file(os.path.join(images, '1.card.png'), 60, 40, 'red')
        self.chip = png_file(os.path.join(images, '2.chip.png'), 60, 40, 'blue')
        self.racks = png_file(os.path.join(images, '3.racks.png'), 60, 40, 'green')
        self.session.change_manifest(lambda entries: [
            {'type': 'image', 'id': 'img-1', 'file': self.card, 'title': 'Arc graphics card', 'query': 'Intel GPU',
             'page': 'https://reviews.example/gpu'},
            {'type': 'image', 'id': 'img-2', 'file': self.chip, 'title': 'Intel Core i9', 'site': 'Wikimedia Commons'},
            {'type': 'image', 'id': 'img-3', 'file': self.racks, 'title': 'Data center', 'site': 'Wikimedia Commons'}])
        self.session.change_manifest(lambda e: e, None)
        with open(os.path.join(self.session.project_dir(), 'profile.json'), 'w') as f:
            json.dump({'entities': [test_evidence.INTEL], 'want': 'specific'}, f)
        text = {self.card: [{'text': 'GUNNIR intel ARC GUNNIR GUNNIR', 'confidence': 1}],
                self.chip: [{'text': 'INTEL® CORE i9', 'confidence': 1}], self.racks: []}
        for target, name, value in ((ocr, 'ocr_binary', lambda: 'ocr'),
                                    (ocr, 'read_text', lambda paths, binary=None: {p: text[p] for p in paths})):
            patcher = mock.patch.object(target, name, side_effect=value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def verdict(self, file):
        entry = next(e for e in self.manifest() if e['file'] == file)
        return entry['evidence']['verdicts']['Intel']

    def test_verdicts_saved_and_unsure_ones_shown(self):
        content = check_assets.check_assets(background=False)
        self.assertEqual((self.verdict(self.card)['shows'], self.verdict(self.card)['confidence']), (False, 'likely'))
        self.assertEqual(self.verdict(self.chip)['specificity'], 'specific')
        self.assertIsNone(self.verdict(self.racks)['shows'])
        self.assertIn('no logo of Intel', content[0])
        self.assertIn('Unsure (1)', content[0])
        self.assertEqual(len(content), 2)  # the sheet to look at

    def test_tag_asset_then_check_script(self):
        check_assets.check_assets(background=False)
        check_assets.tag_asset('img-1', 'Intel', shows=False, specificity='generic', note='a GUNNIR card')
        self.assertEqual(self.verdict(self.card)['shows'], False)
        tools_claims.add_claims(test_claims.CLAIMS)
        report = tools_claims.check_script(lines=[{'text': 'Intel closed at $64.67.', 'assets': ['img-1', 'img-2']},
                                                {'text': 'And its quarter was good.', 'assets': ['img-3']}])
        self.assertIn('WRONG img-1 does not show Intel', report)
        self.assertIn('Claude looked: a GUNNIR card', report)
        self.assertIn('WRONG $64.67: the line says close', report)
        self.assertIn('img-3: unsure it shows Intel', report)  # the line names nothing: the profile's entity


class TestClaimsTool(SessionTest):

    def test_add_needs_meaning_time_and_source(self):
        with self.assertRaises(ToolError) as raised:
            tools_claims.claims('add', entity='Intel', value=16.5e9, definition='value')
        self.assertIn('as_of, source', str(raised.exception))
        tools_claims.claims('add', entity='Intel', metric='revenue', definition='value', value=16.5e9, unit='USD',
                          as_of='Q3 2026', source='Intel earnings release')
        tools_claims.claims('add', entity='Intel', metric='revenue', definition='value', value=16.4e9, unit='USD',
                          as_of='Q3 2026', source='Intel earnings release')   # the same claim, corrected
        listed = tools_claims.claims('list')
        self.assertIn('1 typed claims', listed)
        self.assertIn('$16.40 billion', listed)


def yahoo(days):
    stamps = [int(datetime.datetime(d.year, d.month, d.day, 14, 30, tzinfo=datetime.timezone.utc).timestamp()) for d, _, _ in days]
    return {'chart': {'result': [{'meta': {'symbol': 'INTC', 'longName': 'Intel Corporation', 'currency': 'USD',
                                           'gmtoffset': -18000, 'exchangeTimezoneName': 'America/New_York',
                                           'dataGranularity': '1d'},
                                  'timestamp': stamps,
                                  'indicators': {'quote': [{'close': [c for _, c, _ in days], 'high': [c * 1.02 for _, c, _ in days],
                                                            'low': [c * 0.97 for _, c, _ in days]}],
                                                 'adjclose': [{'adjclose': [a for _, _, a in days]}]}}]}}


class TestDataPack(SessionTest):

    def test_pack_claims_and_honest_start_of_data(self):
        days = test_claims.series([1, -3, 2, -30], start=datetime.date(2026, 10, 26))
        with mock.patch.object(browsing, 'fetch_json', return_value=yahoo(days)):
            text = data_pack.data_pack('INTC', days[-1][0].isoformat())
        self.assertIn('Largest one-day fall in all the data, which starts on 2026-10-26', text)
        self.assertIn('proves nothing about earlier years', text)
        definitions = {c['definition'] for c in claim_sources.claims()}
        self.assertTrue({'close', 'previous_close', 'day_change_pct', 'largest_fall_since', 'intraday_low'} <= definitions)
        self.assertTrue(os.path.isfile(os.path.join(self.tmp, 'test', 'data', 'INTC %s pack history.csv' % days[-1][0])))


class TestNotesClaims(SessionTest):

    def test_sourced_note_numbers_are_typed_claims(self):
        with open(os.path.join(self.session.project_dir(), 'notes.md'), 'w') as f:
            f.write('# Notes\n\n## Numbers checked\n'
                    '- c1 Q3 2026 revenue $16.5B, up 21% year over year (Reuters, AP). 25 Nov\n'
                    '- Data center revenue $7.3B, up 78% (Reuters)\n'
                    '- A guess of $9B with no source\n')
        noted = claim_sources.notes_claims()
        self.assertEqual([(c['value'], c['unit'], c['as_of']) for c in noted][:2], [(16.5e9, 'USD', 'Q3 2026'), (21.0, '%', 'Q3 2026')])
        self.assertEqual(noted[0]['source'], 'Reuters, AP')
        self.assertFalse(any(c['value'] == 9e9 for c in noted))
        tools_claims.add_claims([dict(entity='INTC', definition='ytd_change_pct', value=78.2, unit='%', as_of='2026-10-30',
                                     source='Yahoo Finance')])
        report = tools_claims.check_script(lines=[{'text': 'Revenue: $16.5 billion, up 21%.'},
                                                {'text': 'Data center chips: $7.3 billion, up 78%.'}])
        self.assertNotIn('no source', report)
        self.assertIn('78% = value', report)            # the note about data centers, not the stock's year
        self.assertIn('From the notes', tools_claims.claims('list'))
