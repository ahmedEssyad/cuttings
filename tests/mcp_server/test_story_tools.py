"""The story tools, who holds a role now, notes, coverage and mood footage."""

import json
import os
from unittest import mock

import pytest

pytest.importorskip('mcp')

from cuttings.mcp_server import (  # noqa: E402
    asset_checks, claim_sources, current_people, footage_search, links, profiles, project_videos, searches)
from cuttings.mcp_server.tools import coverage, footage, manifest, profile, source_pack, stories  # noqa: E402
from cuttings.research import (  # noqa: E402
    claim_checks, claim_numbers, claim_words, line_evidence, story_coverage, story_roles)
from tests.research import test_story  # noqa: E402
from tests.support import png_file, SessionTest  # noqa: E402


class TestStoryTools(SessionTest):

    def setUp(self):
        SessionTest.setUp(self)
        with open(os.path.join(self.session.project_dir(), 'profile.json'), 'w') as f:
            json.dump({'entities': [test_story.CLUB], 'want': 'specific'}, f)

    def records(self, titles):
        found = []
        for i, (title, url) in enumerate(titles, 1):
            record = {'type': 'video', 'title': title, 'url': url, 'site': 'YouTube', 'channel': 'c%d' % i}
            self.session.new_id('vid', record)
            found.append(record)
        return found, len(found)

    def test_reaction_footage_keeps_titles_that_say_so_and_merges_twins(self):
        titles = [('Fans react to the final whistle', 'https://www.youtube.com/watch?v=aaaaaaaaaaa'),
                  ('Stadium aerial view', 'https://www.youtube.com/watch?v=bbbbbbbbbbb'),
                  ('Fans react to the final whistle', 'https://www.google.com/goto?url=x')]
        found = self.records(titles)
        found[0][2]['channel'] = found[0][0]['channel']
        with mock.patch.object(searches, 'video_records', return_value=found), \
                mock.patch.object(links, 'look_up_links', return_value=None), \
                mock.patch.object(self.session.images, 'open_url', side_effect=OSError('offline')):
            text = footage.reaction_footage(subject='Real Madrid final')[0]
        self.assertIn('Fans react', text)
        self.assertNotIn('Stadium aerial', text)
        self.assertEqual(text.count('Fans react to the final whistle'), 1)

    def test_coverage_fact_sheet_and_package(self):
        image = png_file(os.path.join(self.session.project_dir('images'), '1.final.png'), 20, 20)
        self.session.change_manifest(lambda e: [{'type': 'image', 'id': 'img-1', 'file': image, 'title': 'final',
                                                 'evidence': {'verdicts': {'Real Madrid': {'shows': True, 'specificity': 'specific'}}}}])
        with open(os.path.join(self.session.project_dir(), 'notes.md'), 'w') as f:
            f.write('## Numbers checked\n- Shirts sold: 2.1 million in 2025 (club report, Marca)\n')
        lines = [{'text': 'Real Madrid sold $2.1 million worth of tickets.'}, {'text': 'The club won the Copa del Rey.'}]
        text = coverage.coverage(lines=lines)
        self.assertIn('| 1 |', text)
        self.assertIn('Copa del Rey', text)
        self.assertTrue(os.path.isfile(os.path.join(self.tmp, 'test', 'coverage-auto.md')))
        self.assertIn('Fact sheet', stories.fact_sheet())
        with mock.patch.object(manifest, 'credits', return_value='credits text'):
            result = source_pack.source_pack(action='editor', lines=lines)
        package = os.path.join(self.tmp, 'test', 'package')
        self.assertTrue(all(os.path.isfile(os.path.join(package, n)) for n in ('story.md', 'fact_sheet.md', 'credits.txt')))
        self.assertIn('1 assets', result)

    def test_editor_folder_without_claims_says_so(self):
        with mock.patch.object(manifest, 'credits', return_value='credits text'):
            result = source_pack.source_pack(action='editor')
        self.assertIn('0 facts', result)
        with open(os.path.join(self.tmp, 'test', 'package', 'fact_sheet.md')) as f:
            self.assertIn('No typed claims yet', f.read())

    def test_coverage_find_looks_for_candidates(self):
        with mock.patch.object(coverage, '_find_work', return_value=['1. candidates']) as work:
            text = coverage.coverage(lines=[{'text': 'The club won the Copa del Rey.'}], find=True, per_line=20,
                                     background=False)
        self.assertEqual((text, work.call_args[0][3]), ('1. candidates', 8))      # at most 8 a line

    def test_visual_ideas_reports_what_exists(self):
        text = footage.visual_ideas('Real Madrid fell to its worst defeat since 2009.')
        self.assertIn('A fall beat', text)
        self.assertIn('A history beat', text)
        self.assertIn('never as proof', text)


class TestWhoHoldsTheRoleNow(SessionTest):
    """Wikidata can be years behind: the entity's own newest material decides, news next."""

    def setUp(self):
        SessionTest.setUp(self)
        self.entity = {'name': 'Intel', 'aliases': ['Intel Corporation'], 'youtube_channels': ['UC1'],
                       'people': [{'name': 'Michelle Johnston Holthaus', 'role': 'chief executive officer',
                                   'start': None, 'end': None, 'current': True},
                                  {'name': 'Pat Gelsinger', 'role': 'chief executive officer', 'start': '2021-02-15',
                                   'end': '2024-12-01', 'current': False}]}
        with open(os.path.join(self.session.project_dir(), 'profile.json'), 'w') as f:
            json.dump({'entities': [self.entity]}, f)

    def test_role_mentions_tied_to_the_entity(self):
        mention = lambda text: story_roles.role_mentions(text, self.entity, 'chief executive officer')  # noqa: E731
        self.assertEqual(mention('At Computex 2026, Intel CEO Lip-Bu Tan outlined'), ['Lip-Bu Tan'])
        self.assertEqual(mention('Lip-Bu Tan, CEO, Intel Corporation'), ['Lip-Bu Tan'])
        self.assertEqual(mention('an opening address from our CEO, Lip-Bu Tan'), ['Lip-Bu Tan'])
        self.assertEqual(mention('Rodrigo Liang, Founder and CEO of SambaNova joins'), [])
        self.assertEqual(mention('Intel CEO Lip-Bu Tan Named As Defendant In New Lawsuit'), ['Lip-Bu Tan'])
        club = {'name': 'Real Madrid', 'aliases': []}
        self.assertEqual(story_roles.role_mentions("Real Madrid's head coach Xabi Alonso said", club, 'head coach'), ['Xabi Alonso'])

    def test_newest_own_material_wins_and_corrects_wikidata(self):
        texts = [('2024-07-29', 'Conversations feat. Intel CEO Pat Gelsinger', '', 'u1'),
                 ('2026-06-02', 'Intel Computex Keynote 2026', 'Intel CEO Lip-Bu Tan outlined the vision', 'u2')]
        with mock.patch.object(current_people, '_video_texts', return_value=texts), \
                mock.patch.object(searches, 'news_records') as news:
            people = current_people.current_people(self.entity)
        news.assert_not_called()
        self.assertEqual((people[0]['name'], people[0]['date']), ('Lip-Bu Tan', '2026-06-02'))
        report = current_people.people_report(self.entity, people)
        self.assertIn('Wikidata still lists Michelle Johnston Holthaus', report[1])
        corrected = {p['name']: p['current'] for p in current_people.with_current(self.entity['people'], people)}
        self.assertEqual(corrected, {'Michelle Johnston Holthaus': False, 'Pat Gelsinger': False, 'Lip-Bu Tan': True})
        # cached in the profile for a week
        saved = profiles.read_profile()['entities'][0]['people_now']
        self.assertEqual(saved['people'][0]['name'], 'Lip-Bu Tan')
        with mock.patch.object(current_people, '_video_texts') as again:
            current_people.current_people(dict(self.entity, people_now=saved))
        again.assert_not_called()

    def test_news_when_its_own_material_names_no_one(self):
        record = {'title': 'Real Madrid head coach Xabi Alonso: "we must improve"', 'published': '2026-11-20',
                  'source': 'Marca', 'link': 'https://marca.example/a'}
        club = {'name': 'Real Madrid', 'aliases': [], 'youtube_channels': [],
                'people': [{'name': 'Carlo Ancelotti', 'role': 'head coach', 'current': True, 'start': '2021-06-01', 'end': None}]}
        with mock.patch.object(searches, 'news_records', return_value=[record]):
            people = current_people.current_people(club)
        self.assertEqual((people[0]['name'], people[0]['source']), ('Xabi Alonso', 'news (Marca)'))
        self.assertIn('Wikidata still lists Carlo Ancelotti', current_people.people_report(club, people)[1])


class TestNotesCoverageAndMood(SessionTest):
    """Notes read exactly, strict coverage, whole names, ids, faces, mood footage."""

    def notes(self, text):
        with open(os.path.join(self.session.project_dir(), 'notes.md'), 'w') as f:
            f.write(text)

    def test_notes_signs_dates_repeats_and_not_used(self):
        self.notes('# Notes\n\n## Numbers checked\n'
                   '- c7 One year: close 25 Nov 2025 35.83 → high close 139.63 on 30 Jun 2026 (3.9×) (Yahoo Finance). 25 Nov\n'
                   '- c8 The market is down 12% in 2026, sales up 21% (IBTimes AU); ~$17B ($17.07B Decrypt, ~$17B IBTimes). 25 Nov\n'
                   '- c3 close 30 Oct 65.76 (Yahoo; Decrypt also gives $65.76). 25 Nov\n\n'
                   '## Disagreements\n- Cost $300M (IBTimes) vs $600M (TweakTown): not used.\n')
        noted = {(c['value'], c['as_of']): c for c in claim_sources.notes_claims()}
        self.assertIn((139.63, '30 Jun 2026'), noted)          # its own date, not the line's first
        self.assertIn((35.83, '25 Nov 2025'), noted)
        self.assertIn((-12.0, '2026'), noted)                  # "down 12%"
        self.assertTrue(any(v == 21.0 for v, _ in noted))      # "up 21%" stays positive
        self.assertEqual(sum(1 for v, _ in noted if v == 17e9), 1)
        self.assertEqual(sum(1 for v, _ in noted if v == 65.76), 1)
        self.assertFalse(any(v in (300e6, 600e6) for v, _ in noted))   # "not used", other section
        self.assertEqual(next(c for (v, _), c in noted.items() if v == 17.07e9)['source'], 'Decrypt')
        self.assertEqual(noted[(139.63, '30 Jun 2026')]['checked'], '25 Nov')

    def test_strict_coverage(self):
        with open(os.path.join(self.session.project_dir(), 'profile.json'), 'w') as f:
            json.dump({'entities': [test_story.CLUB]}, f)
        pictures = []
        for i in range(3):
            path = png_file(os.path.join(self.session.project_dir('images'), '%d.p.png' % i), 10, 10)
            pictures.append({'type': 'image', 'id': 'img-%d' % i, 'file': path,
                             'evidence': {'version': asset_checks.EVIDENCE_VERSION,
                                          'verdicts': {'Real Madrid': {'shows': True, 'specificity': 'specific'}}}})
        old = png_file(os.path.join(self.session.project_dir('images'), '9.old.png'), 10, 10)
        pictures.append({'type': 'image', 'id': 'img-9', 'file': old,     # checked by an older version
                         'evidence': {'version': 1, 'verdicts': {'Real Madrid': {'shows': True, 'specificity': 'specific'}}}})
        self.session.change_manifest(lambda e: pictures)
        text = coverage.coverage(lines=[{'text': 'Real Madrid won again, and its fans sang for an hour after it.'},
                                          {'text': 'Its coach smiled.'},
                                          {'text': 'Shirts of other clubs sell well too.'}])
        self.assertIn('4 assets, 3 checked', text)
        rows = [l for l in text.splitlines() if l.startswith('| ') and l[2].isdigit()]
        self.assertIn('| 3 | img-0, img-1, img-2 |', rows[0])   # 13 words: 3 shots
        self.assertIn('has 0 not used by earlier lines', rows[1])   # never the same pictures again
        self.assertIn('about: none listed', rows[2])   # not counted against the club

    def test_names_and_ids(self):
        self.assertEqual(line_evidence.distinctive_terms('Intel CEO Lip-Bu Tan spoke.', [{'name': 'Intel', 'aliases': []}]),
                         ['Lip-Bu Tan'])
        video = png_file(os.path.join(self.session.project_dir('videos'), '1.v.mp4'), 4, 4)
        self.session.change_manifest(lambda e: [{'type': 'video', 'id': 'vid-old7', 'file': video}])
        with mock.patch('shutil.which', return_value='/usr/bin/ffmpeg'):
            self.assertEqual(project_videos.video_path('vid-old7'), os.path.realpath(video))   # an id of an earlier run

    def test_signs_and_wording(self):
        text = 'up 21% and down 12%, a 5% drop'
        self.assertEqual([claim_numbers.signed(text, n) for n in claim_numbers.numbers(text)], [21.0, -12.0, -5.0])
        self.assertIsNone(claim_numbers.wording('Chip stocks fell too: the index lost 7.2%', claim_numbers.numbers('Chip stocks fell too: the index lost 7.2%')[0]) - {'day_change_pct', 'ytd_change_pct', 'value', claim_words.ANY_CHANGE} or None)

    def test_mood_settings_from_the_entitys_data(self):
        with open(os.path.join(self.session.project_dir(), 'profile.json'), 'w') as f:
            json.dump({'entities': [dict(test_story.CLUB, people=[{'name': 'X', 'role': 'head coach'}])]}, f)
        self.assertIn('fans in stadium reaction', footage_search.mood_settings('Real Madrid'))
        profile.profile('set', mood=['harbour at dawn'])
        self.assertEqual(footage_search.mood_settings('Real Madrid')[0], 'harbour at dawn')


class TestDefaultSubject(SessionTest):

    def test_default_subject_unless_elsewhere(self):
        main = {'name': 'Intel', 'aliases': []}
        self.assertEqual(story_coverage.line_subject('More than $146 billion of market value disappeared.', [main], main), [main])
        self.assertEqual(story_coverage.line_subject('Chip stocks fell too.', [main], main), [])
        self.assertEqual(story_coverage.line_subject('Ses concurrents aussi.', [main], main), [])
        self.assertEqual(story_coverage.line_subject('Its rivals fell too, but it fell more.', [main], main), [])  # mixed: ask

    def test_none_since_the_data_starts(self):
        old = {'definition': 'largest_fall_since', 'value': '1980-03-17', 'unit': 'date',
               'source': 'Yahoo Finance, computed from daily adjusted closes 1980-03-17 to 2026-10-30'}
        self.assertEqual(claim_checks.show(old), 'none since the data starts on 1980-03-17')
        self.assertEqual(claim_checks.show(dict(old, value='1987-10-19')), '1987-10-19')

    def test_coverage_names_checks_from_an_older_version(self):
        path = png_file(os.path.join(self.session.project_dir('images'), '1.p.png'), 10, 10)
        self.session.change_manifest(lambda e: [{'type': 'image', 'id': 'img-1', 'file': path,
                                                 'evidence': {'version': 1, 'verdicts': {'X': {'shows': True}}}}])
        text = coverage.coverage(script='A line.')
        self.assertIn('1 checked with an older version of check_assets', text)
