"""Footage words, visual ideas, coverage, stories, moments, the fact sheet."""

import unittest

import pytest

pytest.importorskip('mcp')

from cuttings.research import (  # noqa: E402
    claim_numbers, line_evidence, story_angles, story_coverage, story_footage, story_moments)


CLUB = {'name': 'Real Madrid', 'aliases': ['Real Madrid CF']}


class TestFootageWords(unittest.TestCase):

    def test_people_and_reactions_in_several_languages(self):
        self.assertGreater(story_footage.footage_score('Head coach press conference after the final', story_footage.PEOPLE_WORDS), 0)
        self.assertGreater(story_footage.footage_score('Fans react to the transfer', story_footage.REACTION_WORDS), 0)
        self.assertGreater(story_footage.footage_score('Réactions des supporters', story_footage.REACTION_WORDS), 0)
        self.assertGreater(story_footage.footage_score('ردود فعل الجماهير', story_footage.REACTION_WORDS), 0)
        self.assertEqual(story_footage.footage_score('Stadium aerial view 4K', story_footage.PEOPLE_WORDS), 0)
        self.assertEqual(story_footage.footage_score('Carlo Ancelotti speaks', story_footage.PEOPLE_WORDS, ['Carlo Ancelotti']), 5)

    def test_queries_use_the_subject_and_the_people(self):
        found = story_footage.queries(story_footage.PEOPLE_QUERIES, 'Real Madrid', ['Carlo Ancelotti'], 'fr')
        self.assertIn('Carlo Ancelotti interview', found)
        self.assertIn('Real Madrid conférence de presse', found)
        self.assertEqual(story_footage.queries(story_footage.REACTION_QUERIES, 'flood in Valencia', (), 'en')[0], 'flood in Valencia reaction')


class TestVisualIdeas(unittest.TestCase):

    def test_beats_of_any_field(self):
        kinds = lambda beat: [k for k, _ in story_coverage.visual_ideas(beat)]  # noqa: E731
        self.assertIn('fall', kinds('Turnout fell to its lowest level since 1958.'))
        self.assertIn('history', kinds('Turnout fell to its lowest level since 1958.'))
        self.assertIn('rise', kinds('Rainfall jumped 40% in a week.'))
        self.assertIn('decision', kinds('The club announced a new coach.'))
        self.assertIn('fall', kinds('انخفض عدد الزوار هذا العام'))


class TestCoverageLine(unittest.TestCase):

    def entry(self, name, shows, level, text=''):
        return {'id': name, 'file': name, 'type': 'image', 'title': text,
                'evidence': {'verdicts': {'Real Madrid': {'shows': shows, 'specificity': level}}, 'picture_text': text}}

    def test_specific_and_exact_counted_and_gaps(self):
        entries = [self.entry('a', True, 'specific'), self.entry('b', True, 'specific', 'Champions League final 2024'),
                   self.entry('c', False, 'generic'), self.entry('d', True, 'related'), {'id': 'e', 'file': 'e'}]
        result = story_coverage.coverage_line('Real Madrid won the Champions League final.', [CLUB], None, entries, [], 'specific')
        self.assertEqual((result['have']['exact'], result['have']['specific'], result['have']['unchecked']), (['b'], ['a'], 1))
        self.assertEqual(result['gaps'], [])
        result = story_coverage.coverage_line('Real Madrid won the Copa del Rey.', [CLUB], None, entries[:1], [], 'specific')
        self.assertIn('nothing shows Copa del Rey', result['gaps'])
        result = story_coverage.coverage_line('The club sold 2.1 million shirts.', [CLUB], CLUB, [], [], 'specific')
        self.assertIn('needs 1 shot of Real Madrid', result['gaps'][0])   # "the club": the profile's entity

    def test_phrases_not_single_words(self):
        self.assertEqual(line_evidence.distinctive_terms('Its Core Ultra chips sold well.', []), ['Core Ultra'])


class TestStories(unittest.TestCase):

    def test_headlines_grouped_by_event(self):
        records = [{'title': 'Storm Boris floods Vienna as Danube rises', 'source': 'BBC', 'published': '2026-09-15'},
                   {'title': 'Danube floods Vienna: Storm Boris toll rises', 'source': 'Reuters', 'published': '2026-09-16'},
                   {'title': 'Vienna Philharmonic announces new season', 'source': 'Der Standard'},
                   {'title': 'Storm Boris: Vienna floods, Danube at record', 'source': 'AP'}]
        groups = story_angles.group_stories(records)
        self.assertEqual(len(groups[0]['records']), 3)
        self.assertEqual(groups[0]['outlets'], ['AP', 'BBC', 'Reuters'])


class TestAnglesAndHooks(unittest.TestCase):

    def test_angles(self):
        used, words = story_angles.angles(['Why did turnout crash?', 'Worst turnout since 1958', 'Turnout: 3 reasons why'])
        self.assertEqual(dict(used)['question'], 1)
        self.assertGreaterEqual(dict(used)['number'], 2)
        self.assertIn('turnout', words)

    def test_first_seconds_of_captions(self):
        vtt = ('WEBVTT\n\n00:00:00.000 --> 00:00:02.000\nThe river rose\n\n00:00:02.000 --> 00:00:04.000\n'
               'The river rose\nfaster than ever\n\n00:00:20.000 --> 00:00:22.000\nlater words')
        self.assertEqual(story_moments.vtt_text(vtt), 'The river rose faster than ever')


class TestMoments(unittest.TestCase):

    def test_quotes_loud_parts_and_runs(self):
        lines = [(1.0, 4.0, 'Hello everyone.'), (5.0, 9.0, 'We sold 2.1 million shirts in one season.'),
                 (10.0, 14.0, 'Real Madrid will play the final in Munich next year.')]
        self.assertEqual([q[2][:5] for q in story_moments.quotable(lines, [CLUB])], ['We so', 'Real '])  # a tie: in time order
        loudness = [(t / 10.0, -30.0) for t in range(100)] + [(10 + t / 10.0, -12.0) for t in range(30)] + \
                   [(13 + t / 10.0, -30.0) for t in range(10)]
        (start, end, peak), = story_moments.loud_moments(loudness)
        self.assertEqual((round(start), round(end), peak), (10, 13, -12.0))
        self.assertEqual(story_moments.parse_ebur128('[Parsed_ebur128_0] t: 1.2  TARGET:-23 LUFS    M: -20.5 S: -21'), [(1.2, -20.5)])
        self.assertEqual(story_moments.parse_scenes('[Parsed_showinfo_1] n:0 pts:1 pts_time:3.04 x'), [3.04])
        self.assertEqual(story_moments.spans_of([1, 2, 3, 10, 11], 1.5), [(1, 3), (10, 11)])


class TestFactSheet(unittest.TestCase):

    def test_single_source_and_disagreement(self):
        made = [dict(entity='Valencia', definition='value', value=-29.9, unit='%', as_of='2026', source='El País only',
                     note='Rainfall'),
                dict(entity='Valencia', definition='close', value=10.0, unit='EUR', as_of='2026-10-30', source='A'),
                dict(entity='Valencia', definition='close', value=11.0, unit='EUR', as_of='2026-10-30', source='B'),
                dict(entity='Valencia', definition='value', value=5.0, unit='%', as_of='2026', source='C', origin='notes',
                     note='only 5 Jul 1974 was worse')]
        table, warnings = story_angles.fact_sheet(made)
        self.assertEqual(len([w for w in warnings if w.startswith('One source only')]), 1)  # "El País only", not "only 5 Jul"
        self.assertTrue(any(w.startswith('Sources differ') for w in warnings))
        self.assertIn('-29.90%', table)
        self.assertEqual(claim_numbers.numbers('(−29.9%) and $15B–$16B')[0]['value'], -29.9)
        self.assertEqual(claim_numbers.numbers('(−29.9%) and $15B–$16B')[2]['value'], 16e9)
