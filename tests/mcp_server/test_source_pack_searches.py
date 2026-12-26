"""source_pack: its searches, and what a first trial on live sites got wrong."""

from unittest import mock

import pytest

pytest.importorskip('mcp')

from mcp.server.mcpserver.exceptions import ToolError  # noqa: E402

from cuttings.mcp_server import candidates, line_reports  # noqa: E402
from cuttings.mcp_server.tools import commons, official, search  # noqa: E402
from cuttings.mcp_server.tools.source_pack import source_pack  # noqa: E402
from cuttings.research import claim_numbers  # noqa: E402
from tests.mcp_server import test_source_pack  # noqa: E402
from tests.support import SessionTest  # noqa: E402

CLUB = test_source_pack.CLUB


class TestCandidates(SessionTest):

    def test_a_refused_search_does_not_stop_the_next(self):
        needs = {'entities': [CLUB], 'terms': ['Copa del Rey']}
        with mock.patch.object(official, 'official_media', side_effect=ToolError('CAPTCHA shown')), \
                mock.patch.object(commons, 'search_commons', return_value=['1 picture\nimg-7  10x10 jpg']) as asked:
            found = candidates.find(needs, 4)
        self.assertEqual(found, [{'failed': 'official_media', 'why': 'CAPTCHA shown'},
                                 {'id': 'img-7', 'how': 'Commons, free licence'}])
        asked.assert_called_once_with('Real Madrid Copa del Rey', limit=4)

    def test_words_make_the_searches_differ_and_none_is_sent_twice(self):
        needs, cache = {'entities': [CLUB], 'terms': []}, {}
        answers = {'Real Madrid stadium': '1\nimg-1  a', 'Real Madrid ': '2\nimg-1  a\nimg-2  b'}
        with mock.patch.object(official, 'official_media', return_value=['nothing']) as own, \
                mock.patch.object(commons, 'search_commons', side_effect=lambda q, limit: [answers.get(q, '')]) as asked:
            first = candidates.find(needs, 4, ['stadium'], cache)
            candidates.find(needs, 4, ['trophies'], cache)
        self.assertEqual([f['id'] for f in first], ['img-1', 'img-2'])
        self.assertEqual([c.args[0] for c in asked.call_args_list], ['Real Madrid stadium', 'Real Madrid ', 'Real Madrid trophies'])
        self.assertEqual(own.call_count, 1)


class TestSeenLive(test_source_pack.PackTest):
    """A first trial called lines ready that were not: one flag under three lines, a population without a source."""

    def test_plural_scales_are_figures(self):
        for text in ('يبلغ عدد السكان 5 ملايين نسمة.', 'La population est de 5 millions.', 'Un marché de 5 milliards.'):
            self.assertEqual(claim_numbers.numbers(text)[0]['value'], 5e9 if 'milliards' in text else 5e6, text)

    def test_dates_and_counts_are_not_passed_over(self):
        self.assertEqual(claim_numbers.left_out('In 1968 the i7 won 15 titles and $3 billion in Q3.'), ['1968', '15'])
        self.start('Real Madrid won 15 titles.')
        self.assertIn('no source confirms the number 15', str(self.built()))
        self.write('claims.json', [{'id': 'c1', 'entity': 'Real Madrid', 'definition': 'value', 'value': 15, 'unit': '',
                                    'as_of': '2024', 'source': 'UEFA'}])
        self.assertNotIn('no source', source_pack('show', open=False))

    def test_a_general_picture_waits_until_someone_picks_it(self):
        record = self.found('Real Madrid flag')
        with mock.patch.object(candidates, 'find', return_value=[{'id': record['id'], 'how': 'Commons'}]):
            self.start('Real Madrid builds stadiums.')
        self.built()
        self.assertIn('[look]', source_pack('show', open=False))
        source_pack('choose', line=1, use=[record['id']])
        self.assertIn('[ready]', source_pack('show', open=False))

    def test_one_picture_under_two_lines_is_said(self):
        self.start('Real Madrid won again.\nReal Madrid has a player.')
        for line in (1, 2):
            source_pack('choose', line=line, use=['img-1'])
        source_pack('build', background=False)
        text = source_pack('show', open=False)
        self.assertIn('1. [ready]', text)
        self.assertIn('2. [look]', text)
        self.assertIn('the same shot is used for line 1', text)

    def test_what_fits_the_line_is_suggested_first(self):
        found = [self.found(t) for t in ('Real Madrid flag', 'Real Madrid stadium at night')]
        with mock.patch.object(candidates, 'find', return_value=[{'id': r['id'], 'how': 'Commons'} for r in found]):
            self.start('Real Madrid builds stadiums.')
        self.assertIn('suggested: %s' % found[1]['id'], source_pack('show', open=False))

    def test_a_file_another_line_uses_is_not_enough_for_this_one(self):
        """Live: "the project has enough for it", and then nothing to suggest."""
        with mock.patch.object(candidates, 'find', return_value=[{'failed': 'search_commons', 'why': 'too busy now'}]):
            self.start('Real Madrid match.\nReal Madrid has a player.')
        self.found()
        source_pack('choose', line=2, use=['img-1'])
        source_pack('build', background=False)
        said = self.start()
        self.assertNotIn('has enough', said)
        self.assertIn('suggested: img-2', source_pack('show', open=False))

    def test_a_general_file_does_not_stop_the_search(self):
        self.start('Real Madrid flag.')
        source_pack('choose', line=1, use=[self.found('Real Madrid flag')['id']])
        source_pack('build', background=False)
        stadium = self.found('Real Madrid stadium at night')
        with mock.patch.object(candidates, 'find', return_value=[{'id': stadium['id'], 'how': 'Commons'}]):
            self.assertIn('1 found', self.start('Real Madrid builds stadiums.'))
        self.assertIn('suggested: %s' % stadium['id'], source_pack('show', open=False))

    def test_scores_ranks_and_models(self):
        for text, said in (('Madrid won 4-0.', ['4-0']), ('Their 15th title', ['15th']), ('In the 1980s', ['1980s']),
                           ('Le 15e titre', ['15e']), ('Born on 12/03/1968', ['12/03/1968']), ('An F-16 in 4K, COVID-19', []),
                           ('The Intel 4004 was first', []), ('Intel 1968', ['1968']), ('Intel has 300 sites', ['300'])):
            self.assertEqual(claim_numbers.left_out(text, ['Intel']), said, text)

    def test_a_line_about_nobody_listed_says_why_it_has_nothing(self):
        self.start('The company also makes phones.')
        self.assertIn('not clear who or what the line is about', source_pack('show', open=False))


class TestWider(test_source_pack.PackTest):

    def wider(self, script, near, google):
        """Start a script whose usual searches give near and whose Google search gives google (titles, or a
        refusal); returns (the reply, the Google queries)."""
        def results(titles):
            return [self.found(t)['id'] for t in titles]

        def images(query, limit, safe_search):
            if isinstance(google, Exception):
                raise google
            return ['found\n' + '\n'.join('%s  10x10' % i for i in results(google))]
        with mock.patch.object(candidates, 'find', return_value=[{'id': i, 'how': 'Commons'} for i in results(near)]), \
                mock.patch.object(search, 'search_images', side_effect=images) as asked:
            said = self.start(script)
        return said, [c.args[0] for c in asked.call_args_list]

    def test_a_weak_line_is_searched_once_with_its_own_words(self):
        said, asked = self.wider('Real Madrid trains in clean rooms.', ['Real Madrid room'], ['Real Madrid clean rooms training'])
        self.assertEqual(asked, ['Real Madrid trains clean rooms'])
        self.assertIn('1 with a wider Google search', said)
        self.assertIn('suggested: img-2', source_pack('show', open=False))
        self.assertEqual(self.wider('Real Madrid trains in clean rooms.', [], ['x'])[1], [])

    def test_a_line_with_fitting_shots_asks_google_nothing(self):
        self.assertEqual(self.wider('Real Madrid trains in clean rooms.', ['Real Madrid clean rooms'], ['x'])[1], [])

    def test_a_captcha_leaves_the_line_for_the_next_start(self):
        said, _ = self.wider('Real Madrid trains in clean rooms.', ['Real Madrid room'], ToolError('CAPTCHA shown'))
        self.assertIn('not finished: CAPTCHA shown', said)
        self.assertEqual(len(self.wider(None, ['Real Madrid room'], ['Real Madrid clean rooms'])[1]), 1)

    def test_a_google_picture_is_never_ready_by_itself(self):
        self.licence = 'unknown - check before use'
        self.wider('Real Madrid trains in clean rooms.', [], ['Real Madrid clean rooms'])
        line = self.built()['lines'][0]
        self.assertEqual(line['status'], 'look')
        self.assertIn('rights of a shot are not known', str(line))

    def test_paid_picture_sites_are_left_out(self):
        for page in ('https://www.alamy.com/x.html', 'https://news.example/x'):
            self.found('Real Madrid clean rooms')['page'] = page
        with mock.patch.object(search, 'search_images', return_value=['2 found\nimg-1  a\nimg-2  b']):
            self.assertEqual(candidates.find_wider(CLUB, ['rooms'], 6), [{'id': 'img-2', 'how': 'Google'}])

    def test_a_plural_in_the_line_matches_one_in_the_caption(self):
        words = ['chips', 'clean', 'rooms']
        self.assertEqual(line_reports.matched({'title': 'Working in the Clean Room'}, words), 2)
        self.assertEqual(line_reports.matched({'title': 'A new chip'}, words), 1)
        self.assertEqual(line_reports.matched({'title': 'Roof cleats'}, words), 0)
