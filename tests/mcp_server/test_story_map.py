"""The story map: events in time, people with their roles at the time, positions in their exact words - each entry
checked against its source."""

import os
from unittest import mock

import pytest

from mcp.server.mcpserver.exceptions import ToolError

pytest.importorskip('mcp')
pytest.importorskip('PIL')

from cuttings.mcp_server import article_store, story_store, transcripts  # noqa: E402
from cuttings.mcp_server.tools import story  # noqa: E402
from cuttings.research import story_map, wiki  # noqa: E402
from tests import support  # noqa: E402

AZIZ_2016 = ('Le président Mohamed Ould Abdel Aziz a déclaré vendredi : « je ne toucherai pas à la constitution '
             'pour briguer un troisième mandat » devant la presse à Nouakchott.')
AZIZ_2018 = ('Le président a estimé que la Constitution « n\'est pas intouchable », a rapporté la BBC. '
             'Selon lui, le peuple peut décider de tout changement.')


class StoryTest(support.SessionTest):

    def setUp(self):
        support.SessionTest.setUp(self)
        for number, (text, published, site) in enumerate([(AZIZ_2016, '2016-10-21', 'BBC'),
                                                           (AZIZ_2018, '2018-09-21', 'BBC Afrique')], 1):
            url = 'https://example.com/%d' % number
            self.session.results['news-s%d' % number] = {'id': 'news-s%d' % number, 'type': 'news', 'link': url,
                                                         'title': 'Aziz %d' % number, 'source': site,
                                                         'published': published + ' 07:00 UTC'}
            article_store.save([url], 'Title', text, {'url': url, 'published': published, 'site': site})
        self.session.results['news-s3'] = {'id': 'news-s3', 'type': 'news', 'link': 'https://example.com/3',
                                           'title': 'Not read', 'source': 'Cridem', 'published': '2019-01-16 07:00 UTC'}

    def aziz(self):
        story.story('add_person', name='Mohamed Ould Abdel Aziz', also=['محمد ولد عبد العزيز'],
                    role='President of Mauritania', since='2009-08-05', until='2019-08-01')


class TestPeople(StoryTest):

    def test_a_close_name_is_asked_about(self):
        self.aziz()
        with self.assertRaises(ToolError) as said:
            story.story('add_person', name='Mohamed Ould Abdelaziz')
        self.assertIn('close to p-1', str(said.exception))
        story.story('spelling', person='p-1', name='Mohamed Ould Abdelaziz')
        self.assertEqual(story_store.load()['people'][0]['also'], ['محمد ولد عبد العزيز', 'Mohamed Ould Abdelaziz'])
        story.story('add_person', name='Mohamed Ould Ghazouani', distinct=True)
        self.assertEqual(len(story_store.load()['people']), 2)

    def test_roles_at_a_date(self):
        self.aziz()
        person = story_store.load()['people'][0]
        self.assertEqual(story_map.roles_at(person, '2016-10'), ['President of Mauritania'])
        self.assertEqual(story_map.roles_at(person, '2020'), [])

    def test_offices_from_wikidata(self):
        entity = {'claims': {'P39': [{'rank': 'normal', 'mainsnak': {'datavalue': {'value': {'id': 'Q1'}}},
                                      'qualifiers': {'P580': [{'datavalue': {'value': {'time': '+2019-08-01T00:00:00Z'}}}]}}]}}
        replies = [{'search': [{'id': 'Q12241106', 'label': 'x', 'description': 'y'}]},
                   {'entities': {'Q12241106': entity}},
                   {'entities': {'Q1': {'labels': {'en': {'value': 'President of Mauritania'}}}}}]
        with mock.patch.object(story_store.browsing, 'fetch_json', side_effect=replies):
            said = story.story('add_person', name='Mohamed Ould Ghazouani', wikidata=True)
        self.assertIn('1 office(s)', said)
        roles = story_store.load()['people'][0]['roles']
        self.assertEqual(roles, [{'role': 'President of Mauritania', 'since': '2019-08-01', 'until': None,
                                  'source': 'Wikidata Q12241106'}])
        self.assertTrue(wiki.positions_held(entity))


class TestEvents(StoryTest):

    def test_an_event_with_people_and_sources(self):
        self.aziz()
        said = story.story('add_event', date='2016-10-21', what='Aziz rules out a third term', sources=['news-s1'],
                           people=['Mohamed Ould Abdelaziz'.replace('Abdelaziz', 'Abdel Aziz')], kind='statement')
        self.assertIn('Recorded ev-1', said)
        shown = story.story()
        self.assertIn('ev-1  2016-10-21 [statement] - Aziz rules out a third term | who: Mohamed Ould Abdel Aziz '
                      '(President of Mauritania)', shown)
        self.assertIn('sources: BBC, 2016-10-21', shown)

    def test_an_event_after_its_report_is_refused(self):
        with self.assertRaises(ToolError) as said:
            story.story('add_event', date='2017-03', what='Referendum called', sources=['news-s1'])
        self.assertIn('after BBC published it', str(said.exception))

    def test_a_spelling_not_yet_recorded_points_to_the_close_name(self):
        self.aziz()
        with self.assertRaises(ToolError) as said:
            story.story('add_event', date='2016-10', what='x', sources=['news-s1'], people=['Mohamed Ould Abdelaziz'])
        self.assertIn("close: p-1 'Mohamed Ould Abdel Aziz'", str(said.exception))

    def test_unknown_people_and_unread_sources(self):
        with self.assertRaises(ToolError):
            story.story('add_event', date='2019-01', what='Door closed', sources=['news-s3'], people=['Nobody'])
        said = story.story('add_event', date='2019-01', what='Door closed', sources=['news-s3'])
        self.assertIn('Not read yet: news-s3', said)

    def test_events_are_shown_oldest_first(self):
        story.story('add_event', date='2018', what='Later', sources=['news-s2'])
        story.story('add_event', date='about 2016', what='Earlier', sources=['news-s1'])
        shown = story.story()
        self.assertLess(shown.index('Earlier'), shown.index('Later'))
        self.assertIn('about 2016', shown)


class TestPositions(StoryTest):

    def test_own_words_then_a_change(self):
        self.aziz()
        story.story('add_position', person='p-1', question='A third term', stance='against',
                    quote='je ne toucherai pas à la constitution', source='news-s1')
        said = story.story('add_position', person='Mohamed Ould Abdel Aziz', question='a third term',
                           stance='open to changing the constitution', quote="n'est pas intouchable", source='news-s2',
                           changed=True)
        self.assertIn('1 earlier position(s)', said)
        positions = story_store.load()['positions']
        self.assertEqual([p['words'] for p in positions], ['own words', 'own words'])
        self.assertEqual(positions[1]['question'], 'A third term')      # one wording per question
        shown = story.story(question='third term')
        self.assertIn('[changed]', shown)
        self.assertIn('[latest]', shown)
        self.assertLess(shown.index('2016-10-21'), shown.index('2018-09-21'))
        self.assertEqual(shown.count('[changed]'), 1)      # only where it was said to differ

    def test_words_not_in_quotation_marks_are_the_outlets_account(self):
        self.aziz()
        story.story('add_position', person='p-1', question='A third term', stance='the people decide',
                    quote='le peuple peut décider de tout changement', source='news-s2')
        self.assertEqual(story_store.load()['positions'][0]['words'], 'reported by BBC Afrique')

    def test_a_quote_not_in_the_source_is_refused(self):
        self.aziz()
        with self.assertRaises(ToolError) as said:
            story.story('add_position', person='p-1', question='A third term', stance='for',
                        quote='je veux un troisième mandat', source='news-s1')
        self.assertIn('not in the text', str(said.exception))

    def test_an_unread_source_is_read_first(self):
        self.aziz()
        with self.assertRaises(ToolError) as said:
            story.story('add_position', person='p-1', question='A third term', stance='x', quote='a b c d',
                        source='news-s3')
        self.assertIn('read_article', str(said.exception))

    def test_said_in_a_video(self):
        self.aziz()
        path = support.png_file(os.path.join(self.session.project_dir('videos'), '1.speech.mp4'), 4, 4)
        self.session.add_to_manifest({'type': 'video', 'id': 'vid-s1', 'file': path, 'site': 'YouTube',
                                      'published': '2019-01-15', 'source_url': 'https://youtu.be/x'})
        words = [[10.0, 10.5, 'je'], [10.5, 11.0, 'ne'], [11.0, 11.6, 'serai'], [11.6, 12.0, 'pas'],
                 [12.0, 12.6, 'candidat']]
        with mock.patch.object(transcripts, 'load_transcript', return_value={'words': words}):
            said = story.story('add_position', person='p-1', question='A third term', stance='not running',
                               quote='je ne serai pas candidat', source='vid-s1')
        self.assertIn('own words, said at 0:10', said)

    def test_remove_keeps_references_whole(self):
        self.aziz()
        story.story('add_event', date='2016-10-21', what='x', sources=['news-s1'], people=['p-1'])
        with self.assertRaises(ToolError):
            story.story('remove', id='p-1')
        story.story('remove', id='ev-1')
        story.story('remove', id='p-1')
        self.assertIn('empty', story.story())


class TestCheck(StoryTest):

    def test_check_through_the_tool(self):
        self.aziz()
        story.story('add_position', person='p-1', question='A third term', stance='against',
                    quote='je ne toucherai pas à la constitution', source='news-s1')
        story.story('add_event', date='2018-09-21', what='Aziz says the constitution is not untouchable',
                    sources=['news-s2'], people=['p-1'])
        said = story.story('check')
        self.assertIn('[stale view]', said)
        self.assertIn('[one source]', said)
        self.assertIn('[one side]', said)
        self.assertNotIn('[not read]', said)

    def test_an_empty_map_has_nothing_to_ask(self):
        self.assertIn('nothing to ask', story.story('check'))


class TestPhotoAndBoard(StoryTest):

    def picture(self):
        path = support.png_file(os.path.join(self.session.project_dir('images'), '1.aziz.png'), 8, 8)
        self.session.add_to_manifest({'type': 'image', 'id': 'img-b1', 'file': path, 'source_url': 'https://commons.x/a'})
        return path

    def test_a_photo_is_a_project_picture(self):
        self.aziz()
        self.picture()
        said = story.story('photo', person='p-1', photo='img-b1')
        self.assertIn('the user has confirmed', said)
        self.assertEqual(story_store.load()['people'][0]['photo'], 'img-b1')
        with self.assertRaises(ToolError):
            story.story('photo', person='p-1', photo='img-none')

    def test_the_board_shows_the_map_escaped_and_in_both_directions(self):
        from cuttings.mcp_server import story_board
        from cuttings.mcp_server.tools import board
        self.aziz()
        self.picture()
        story.story('photo', person='p-1', photo='img-b1')
        story.story('add_event', date='2016-10-20', what='Aziz <script>x</script> rules out', sources=['news-s1'],
                    people=['p-1'], kind='statement')
        story.story('add_position', person='p-1', question='A third term', stance='against',
                    quote='je ne toucherai pas à la constitution', source='news-s1')
        with mock.patch.object(story_board, 'open_page') as opened:
            said = board.storyboard()
        opened.assert_called_once()
        self.assertIn('1 events, 1 people, 1 views on 1 question(s)', said)
        page = open(os.path.join(self.tmp, 'test', 'storyboard.html'), encoding='utf-8').read()
        self.assertIn('&lt;script&gt;', page)
        self.assertNotIn('<script>', page)
        self.assertIn('images/1.aziz.png', page)                         # the project's own file, relative
        self.assertIn('<bdi>President of Mauritania</bdi> <span>(2009-08-05 to 2019-08-01)</span>', page)
        self.assertIn('2016-10-20', page)

    def test_leads_are_results_of_searches_not_in_the_map(self):
        from cuttings.mcp_server import result_store, story_board
        result_store.log_search('timeline', {'query': 'mandat'}, [self.session.results['news-s1'],
                                                                 self.session.results['news-s3']])
        story.story('add_event', date='2016-10-20', what='x', sources=['news-s1'])
        data = story_board.build()
        self.assertEqual([lead['id'] for lead in data['leads']], ['news-s3'])
