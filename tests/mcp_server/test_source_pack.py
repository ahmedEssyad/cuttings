"""source_pack: a script in, a folder of sourced material out (no network: searches and downloads faked)."""

import csv
import json
import os
from unittest import mock

import pytest

pytest.importorskip('mcp')

from mcp.server.mcpserver.exceptions import ToolError  # noqa: E402

from cuttings.mcp_server import asset_checks, candidates, pack_store, pack_work, result_store  # noqa: E402
from cuttings.mcp_server.saving import batch  # noqa: E402
from cuttings.mcp_server.tools import claims, search  # noqa: E402
from cuttings.mcp_server.tools.source_pack import source_pack  # noqa: E402
from tests.support import png_file, SessionTest  # noqa: E402

CLUB = {'name': 'Real Madrid', 'aliases': ['ريال مدريد']}
CC = 'CC BY-SA 4.0 - by A. Photographer (attribution required)'


class PackTest(SessionTest):

    def setUp(self):
        SessionTest.setUp(self)
        self.base = self.session.project_dir()
        self.write('profile.json', {'entities': [CLUB], 'want': 'specific'})
        self.searched, self.licence, self.shows = [], CC, True
        for target, name, fake in ((candidates, 'find', self.find), (search, 'search_images', lambda *_, **__: ['No images']),
                                   (batch, 'download_items', self.download),
                                   (asset_checks, 'check_assets_work', self.check)):
            patch = mock.patch.object(target, name, side_effect=fake)
            patch.start()
            self.addCleanup(patch.stop)

    def write(self, name, value):
        with open(os.path.join(self.base, name), 'w', encoding='utf-8') as f:
            json.dump(value, f)

    def found(self, title='Real Madrid player: match won again, closed, مباراة', kind='img'):
        record = {'type': {'img': 'image', 'news': 'news'}[kind], 'title': title, 'site': 'Wikimedia Commons',
                  'url': 'https://example.org/%d.png' % len(self.session.results), 'license_hint': self.licence,
                  'page': 'https://example.org/page'}
        self.session.new_id(kind, record)
        return record

    def find(self, needs, per_line, *_):
        self.searched.append(needs['entities'][0]['name'])
        return [{'id': self.found()['id'], 'how': 'Commons, free licence'} for _ in range(2)]

    def download(self, ids, height, size, job=None, **_):
        for item in ids:
            record = self.session.result(item)
            path = png_file(os.path.join(self.session.project_dir('images'), '%s.png' % item), 30, 20)
            record['file'] = path
            self.session.add_to_manifest({'type': 'image', 'id': item, 'file': path, 'title': record['title'],
                                          'source_url': record['url'], 'license_hint': record['license_hint']})
        return ['%s: saved' % item for item in ids]

    def check(self, job, entries, entities, project):
        files = [e['file'] for e in entries]
        verdict = {'shows': self.shows, 'specificity': 'specific', 'reasons': ['its caption'], 'confidence': 'likely'}

        def record(every):
            for entry in every:
                if entry['file'] in files:
                    entry['evidence'] = {'version': asset_checks.EVIDENCE_VERSION,
                                         'verdicts': {e['name']: verdict for e in entities}}
            return every
        self.session.change_manifest(record)

    def start(self, script=None, **more):
        said = source_pack('start', script=script, background=False, **more)
        # a new text is split first; start alone then searches the lines with their own words
        return said + source_pack('start', background=False) if 'Not searched yet' in said else said

    def built(self):
        source_pack('choose', accept=True)
        source_pack('build', background=False)
        with open(os.path.join(self.base, 'source-pack', 'pack.json'), encoding='utf-8') as f:
            return json.load(f)


class TestFromScriptToPack(PackTest):

    def test_a_line_becomes_ready_with_its_files_sources_and_credits(self):
        self.assertIn('1 lines: 1 new', self.start('Real Madrid won again.'))
        self.assertIn('suggested: img-1', source_pack('show', open=False))
        self.assertEqual(self.session.manifest(), [])            # nothing is downloaded before build
        pack = self.built()
        self.assertEqual(pack['counts'], {'ready': 1, 'look': 0, 'missing': 0})
        media = pack['lines'][0]['shots'][0]['media']
        folder = os.path.join(self.base, 'source-pack')
        self.assertTrue(media.startswith('media/01-1-Real Madrid player') and os.path.isfile(os.path.join(folder, media)))
        self.assertTrue(os.path.isfile(os.path.join(self.base, 'images', 'img-1.png')))      # the original stays
        with open(os.path.join(folder, 'index.html'), encoding='utf-8') as f:
            page = f.read()
        self.assertIn('Ready', page)
        self.assertNotIn('<script', page)
        with open(os.path.join(folder, 'credits.txt'), encoding='utf-8') as f:
            self.assertIn('Real Madrid player', f.read())

    def test_nothing_of_this_computer_or_for_claude_reaches_the_client(self):
        self.licence = 'unknown'
        self.start('Real Madrid earned $3 billion.')
        self.built()
        folder = os.path.join(self.base, 'source-pack')
        for name in ('index.html', 'pack.json', 'sources.csv', 'credits.txt', 'fact_sheet.md'):
            with open(os.path.join(folder, name), encoding='utf-8') as f:
                text = f.read()
            for word in (self.tmp, 'tag_asset', 'action=', 'source_pack('):
                self.assertNotIn(word, text, name)

    def test_a_rebuild_removes_only_its_own_old_files(self):
        self.start('Real Madrid won again.')
        old = self.built()['lines'][0]['shots'][0]['media']
        folder = os.path.join(self.base, 'source-pack')
        mine = png_file(os.path.join(folder, 'media', 'mine.png'), 5, 5)
        source_pack('choose', line=1, use=[self.found('Real Madrid stadium')['id']])
        source_pack('build', background=False)
        self.assertFalse(os.path.exists(os.path.join(folder, old)))
        self.assertTrue(os.path.isfile(mine))

    def test_a_web_title_cannot_run_as_a_formula(self):
        self.start('Real Madrid won again.')
        record = self.found('=HYPERLINK("http://x")<script>')
        source_pack('choose', line=1, use=[record['id']])
        source_pack('build', background=False)
        with open(os.path.join(self.base, 'source-pack', 'sources.csv'), encoding='utf-8-sig', newline='') as f:
            row = list(csv.DictReader(f))[0]
        self.assertTrue(row['what'].startswith("'="))
        with open(os.path.join(self.base, 'source-pack', 'index.html'), encoding='utf-8') as f:
            self.assertNotIn('<script', f.read())


class TestLinesThatAreNotReady(PackTest):

    def status(self, script, **more):
        self.start(script, **more)
        line = self.built()['lines'][0]
        return line['status'], ' | '.join(p['text'] for p in line['problems'])

    def test_a_figure_without_a_source(self):
        status, why = self.status('Real Madrid earned $3 billion.')
        self.assertEqual(status, 'missing')
        self.assertIn('no source for $3 billion', why)

    def test_a_figure_used_with_the_wrong_meaning(self):
        self.write('claims.json', [{'id': 'c1', 'entity': 'Real Madrid', 'definition': 'intraday_low', 'value': 64.67,
                                    'unit': 'USD', 'as_of': '2026-10-30', 'source': 'Exchange'}])
        status, why = self.status('Real Madrid closed at $64.67.')
        self.assertEqual(status, 'missing')
        self.assertIn('does not match its source', why)

    def test_a_sourced_figure_is_shown_with_its_source(self):
        self.write('claims.json', [{'id': 'c1', 'entity': 'Real Madrid', 'definition': 'close', 'value': 64.67, 'unit': 'USD',
                                    'as_of': '2026-10-30', 'source': 'Exchange', 'source_url': 'https://example.org/q'}])
        self.start('Real Madrid closed at $64.67.')
        line = self.built()['lines'][0]
        self.assertEqual((line['status'], line['claims'][0]['source']), ('ready', 'Exchange'))

    def test_a_sourced_date_confirms_its_year_and_day(self):
        """Live: a claim with unit="date" ended the pack with "could not convert string to float"."""
        self.start('Real Madrid was founded on 6 March 1902 with 11 players and a budget of $5 million.')
        self.assertIn('the number 1902', source_pack('show', open=False))
        claims.claims('add', entity='Real Madrid', metric='foundation', definition='event_date', value='1902-03-06', unit='date',
                      as_of='1902-03-06', source='Real Madrid')
        said = source_pack('show', open=False)
        for number, confirmed in (('1902', True), ('6', True), ('11', False)):
            self.assertEqual('the number %s ' % number not in said, confirmed, number)
        self.assertIn('no source for $5 million', said)
        with open(os.path.join(self.session.project_dir(), 'source_pack.html'), encoding='utf-8') as page:
            self.assertEqual(page.read().count('<strong>1902-03-06</strong>'), 1)

    def test_rights_unknown(self):
        self.licence = 'unknown'
        status, why = self.status('Real Madrid won again.')
        self.assertEqual(status, 'look')
        self.assertIn('rights of a shot are not known', why)

    def test_a_licence_that_limits_the_use(self):
        self.licence = 'CC BY-NC 4.0'
        status, why = self.status('Real Madrid lost again.')
        self.assertEqual(status, 'look')
        self.assertIn('limits commercial use', why)

    def test_a_picture_of_something_else_is_not_handed_over(self):
        self.shows = False
        self.start('Real Madrid won again.')
        line = self.built()['lines'][0]
        self.assertEqual((line['status'], line['shots'][0]['media']), ('missing', None))
        self.assertEqual(os.listdir(os.path.join(self.base, 'source-pack', 'media')), [])

    def test_a_line_about_nobody_listed_waits_for_someone_to_look(self):
        self.start(lines=[{'text': 'Rain fell all night.', 'about': 'none'}])
        self.assertEqual(self.searched, [])
        source_pack('choose', line=1, use=[self.found('rain')['id']])
        source_pack('build', background=False)
        self.assertIn('[look]', source_pack('show', open=False))

    def test_nothing_found(self):
        with mock.patch.object(candidates, 'find', return_value=[]):
            self.start('Real Madrid won again.')
        text = source_pack('show', open=False)
        self.assertIn('[missing]', text)
        self.assertIn('has 0 of the 1 shot', text)
        with self.assertRaisesRegex(ToolError, 'No shot is chosen'):
            source_pack('build', background=False)


class TestGoingOn(PackTest):

    def test_an_edited_line_is_the_only_one_searched_again(self):
        self.start('Real Madrid won again.\nReal Madrid sold a player.')
        source_pack('choose', line=1, use=['img-1'])
        self.assertEqual(len(self.searched), 2)
        self.assertIn('1 new, 1 kept', self.start('Real Madrid bought a player.\nReal Madrid won again.'))
        self.assertEqual(len(self.searched), 3)
        lines = pack_store.load()['lines']
        self.assertEqual([l['chosen'] for l in lines], [[], ['img-1']])       # it moved with its choice

    def test_a_captcha_stops_its_line_only_and_the_next_start_goes_on(self):
        answers = [[{'failed': 'official_media', 'why': 'CAPTCHA shown: solve it'}], self.find]

        def find(needs, per_line, *_):
            answer = answers.pop(0)
            return answer if isinstance(answer, list) else answer(needs, per_line)
        with mock.patch.object(candidates, 'find', side_effect=find):
            self.start('Real Madrid won again.\nReal Madrid sold a player.')
        first, second = pack_store.load()['lines']
        self.assertEqual((first['searched'], second['searched']), (False, True))
        self.assertIn('search not finished: CAPTCHA shown', source_pack('show', open=False))
        self.start()
        first, second = pack_store.load()['lines']
        self.assertEqual((first['searched'], first['paused'], len(self.searched)), (True, None, 2))

    def test_ids_and_choices_hold_after_a_restart(self):
        self.start('Real Madrid won again.')
        result_store.keep(list(self.session.results.values()))
        source_pack('choose', accept=True)
        self.session.results = {}
        source_pack('build', background=False)
        self.assertIn('[ready]', source_pack('show', open=False))

    def test_a_picture_already_there_under_another_id(self):
        self.start('Real Madrid won again.')
        self.download(['img-1'], None, None)

        def same(ids, *_, **__):
            self.session.result(ids[0])['file'] = self.session.result('img-1')['file']
            return ['%s: not saved again - the same picture' % ids[0]]
        source_pack('choose', line=1, use=['img-2'])
        with mock.patch.object(batch, 'download_items', side_effect=same):
            source_pack('build', background=False)
        self.session.results = {}
        self.assertEqual(pack_store.load()['lines'][0]['chosen'], ['images/img-1.png'])
        self.assertIn('[ready]', source_pack('show', open=False))

    def test_a_shot_that_could_not_be_saved_says_why(self):
        self.start('Real Madrid won again.')
        source_pack('choose', accept=True)
        with mock.patch.object(batch, 'download_items', return_value=['img-1: the site refused']):
            source_pack('build', background=False)
        text = source_pack('show', open=False)
        self.assertIn('[missing]', text)
        self.assertIn('the site refused', text)

    def test_one_build_at_a_time(self):
        self.start('Real Madrid won again.')
        source_pack('choose', accept=True)
        self.assertTrue(pack_work.claim_work('build', 'test'))
        self.addCleanup(pack_work.free_work, 'build', 'test')
        with self.assertRaisesRegex(ToolError, 'being built already'):
            source_pack('build', background=False)

    def test_an_arabic_script(self):
        self.start('فاز ريال مدريد بالمباراة.')
        line = self.built()['lines'][0]
        self.assertEqual((line['status'], line['about']), ('ready', ['Real Madrid']))

    def test_choices_must_exist_and_be_pictures(self):
        self.start('Real Madrid won again.')
        with self.assertRaises(ToolError):
            source_pack('choose', line=1, use=['img-999'])
        with self.assertRaisesRegex(ToolError, 'capture it first'):
            source_pack('choose', line=1, use=[self.found(kind='news')['id']])
        with self.assertRaisesRegex(ToolError, 'line is 1 to 1'):
            source_pack('choose', line=4, use=['img-1'])
