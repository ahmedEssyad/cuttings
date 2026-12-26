"""Cases met in use: a part of a video that never came, Google links read_article could not follow,
outlets that refuse the tool, late coverage taken for news, whisper on music, wordmarks for icons, time names,
an Instagram caption behind a login wall, downloads into a project carried over from the last session."""

import datetime
import os
import threading
import time
import unittest
from unittest import mock

import pytest

from mcp.server.mcpserver.exceptions import ToolError

pytest.importorskip('mcp')
pytest.importorskip('PIL')

from cuttings.mcp_server import (  # noqa: E402
    article_routes, links, outlet_sources, same_story, searches, state, story_dates, transcripts)
from cuttings.mcp_server.saving import part_fallback, tracking  # noqa: E402
from cuttings.mcp_server.tools import download, pages  # noqa: E402
from cuttings.media import timed_words  # noqa: E402
from cuttings.search import google_params  # noqa: E402
from tests import support  # noqa: E402


def news(n, published, title, source):
    return {'id': 'news-d%d' % n, 'type': 'news', 'title': title, 'source': source, 'published': published,
            'link': 'https://example.com/%d' % n, 'do_not_show': []}


class TestPartThatNeverComes(support.SessionTest):

    def test_no_data_for_the_stall_time_stops_the_fetch_once(self):
        stopped, seen = [], []
        watch = tracking.PartWatch(self.tmp, {'bytes': 16e6}, 'vid-1', lambda text, **facts: seen.append((text, facts)),
                                   stop=lambda: stopped.append(1), stall=30)
        watch.look(time.time())
        self.assertFalse(watch.stalled)
        watch.last_change -= 31
        watch.look(time.time() - 31)
        watch.look(time.time() - 32)
        self.assertTrue(watch.stalled)
        self.assertEqual(stopped, [1])
        self.assertIn('no data for 30 s while finding the part', seen[-1][0])
        self.assertTrue(seen[-1][1]['stalled'])       # job_status shows it on the item

    def test_cancel_stops_a_part_too(self):
        stopped, cancel = [], threading.Event()
        watch = tracking.PartWatch(self.tmp, {'bytes': 16e6}, 'vid-1', lambda text, **facts: None,
                                   stop=lambda: stopped.append(1), cancel=cancel)
        cancel.set()
        watch.look(time.time())
        self.assertEqual(stopped, [1])

    def test_a_stalled_part_is_cut_from_the_whole_video(self):
        asked = []

        class Videos(object):
            def download_video(self, url, folder, number, height, proxy, title, max_filesize=None, progress_hook=None,
                               cookie_provider=None, part=None, before=None):
                asked.append(part)
                if part:
                    time.sleep(1.6)             # the watch finds no data and stops it
                    return 'fail', 'ffmpeg exited with code 255', None
                whole = os.path.join(folder, '0.Talk [abc].mp4')
                open(whole, 'wb').write(b'x' * 5000)
                return 'success', 'Completed', whole
        progress = []
        with mock.patch.object(tracking, 'STALL_SECONDS', 0.5), \
                mock.patch.object(part_fallback, 'stop_fetch', return_value=1) as stop, \
                mock.patch.object(part_fallback, 'cut', side_effect=lambda path, part, seconds: (path + '.cut', 793.5)) as cut:
            status, message, path, how = part_fallback.fetch(
                Videos(), 'https://youtu.be/abcdefghijk', self.tmp, 1440, 'Talk', 2000, None, 'vid-1',
                lambda text, **facts: progress.append(text), {'bytes': 16e6}, {}, (795.0, 900.0))
        self.assertEqual(asked, [(795.0, 900.0), None])
        self.assertTrue(stop.called)
        self.assertEqual((status, path), ('success', os.path.join(self.tmp, '0.Talk [abc].mp4.cut')))
        self.assertEqual(cut.call_args[0][1], (795.0, 900.0))
        self.assertIn('the whole video was fetched and the part cut from it', how)
        self.assertIn('starts at the keyframe at 13:13.5, 1.5 s before the time asked', how)

    def test_a_part_that_comes_is_not_fetched_twice(self):
        class Videos(object):
            def download_video(self, *args, **kwargs):
                return 'success', 'Completed', '/x/part.mp4'
        result = part_fallback.fetch(Videos(), 'u', self.tmp, 720, 't', 2000, None, 'vid-1', lambda *a, **k: None,
                                     {}, {}, (10.0, 20.0))
        self.assertEqual(result, ('success', 'Completed', '/x/part.mp4', ''))


class TestGoogleLinksReadArticleWaitsFor(support.SessionTest):

    def test_the_background_lookup_answer_is_taken(self):
        record = {'id': 'news-l1', 'type': 'news', 'title': 'A headline of the story', 'source': 'Unite.AI',
                  'link': 'https://www.google.com/goto?url=x'}
        self.session.results['news-l1'] = record
        state.session.resolve_lock.acquire()      # the job after the search holds the lookups

        def job():
            time.sleep(1.2)
            record['google_link'], record['link'] = record['link'], 'https://www.unite.ai/the-article/'
            time.sleep(0.5)
            state.session.resolve_lock.release()
        threading.Thread(target=job).start()
        with mock.patch.object(links, 'google_link', side_effect=AssertionError('not looked up twice')):
            self.assertEqual(links.looked_up('https://www.google.com/goto?url=x'), ('https://www.unite.ai/the-article/', ''))

    def test_google_waits_then_the_publisher_route(self):
        record = {'id': 'news-l2', 'type': 'news', 'title': 'Asharq headline', 'source': 'Asharq Bloomberg',
                  'link': 'https://www.google.com/goto?url=y'}
        self.session.results['news-l2'] = record
        with mock.patch.object(links, 'google_link', return_value=(record['link'], 'lookups pause for 15 minutes')), \
                mock.patch.object(article_routes, 'find', return_value=('https://asharqbusiness.com/a/1', '')):
            self.assertEqual(links.looked_up(record['link']), ('https://asharqbusiness.com/a/1', ''))

    def test_an_article_older_than_the_feed_is_found_in_the_archive(self):
        record = {'title': 'Meta unveils Muse Video 2 model for creators', 'source': 'Unite.AI',
                  'published': '2026-12-16 09:00 UTC'}
        archive = [('meta unveils muse video 2 model for creators', 'https://www.unite.ai/meta-unveils-muse-video-2/')]
        with mock.patch.object(article_routes, 'outlet_site', return_value='https://www.unite.ai/'), \
                mock.patch.object(article_routes, 'listed_on', return_value=[('Other news today', 'https://www.unite.ai/o/')]), \
                mock.patch.object(outlet_sources, 'listed', return_value=archive) as listed:
            self.assertEqual(article_routes.find(record), ('https://www.unite.ai/meta-unveils-muse-video-2/', ''))
        self.assertEqual(listed.call_args[0], ('unite.ai', datetime.date(2026, 12, 13), datetime.date(2026, 12, 19)))


class TestSameStoryElsewhere(support.SessionTest):

    def setUp(self):
        support.SessionTest.setUp(self)
        group = ['news-d1', 'news-d2', 'news-d3']
        for record in (news(1, '2026-12-20', 'Meta launches Muse Video 2', 'Reuters'),
                       news(2, '2026-12-20', 'Meta launches Muse Video 2 for creators', 'Reuters'),
                       news(3, '2026-12-20', 'Muse Video 2: what Meta launched', 'The Verge')):
            record['story_group'] = group
            self.session.results[record['id']] = record

    def test_a_refusal_reads_another_outlet(self):
        def read(article, part, cookies, fresh):
            if article == 'news-d1':
                raise ToolError('The site shows a check or refuses access (HTTP 401 denied access, reuters.com).')
            return 'Title: Meta video model launched\nStatus: ok'
        with mock.patch.object(pages, '_read', side_effect=read), \
                mock.patch.object(state.session, 'check_waiting', return_value=None):
            reply = pages.read_article('news-d1')
        self.assertIn('Read instead: the same story from The Verge (news-d3). Cite The Verge', reply)
        self.assertTrue(reply.endswith('Title: Meta video model launched\nStatus: ok'))

    def test_a_sign_in_gate_is_not_read_instead(self):
        def read(article, part, cookies, fresh):
            if article == 'news-d1':
                raise ToolError('The site shows a check or refuses access (HTTP 401).')
            return 'Title: x\nStatus: signin-gate - the page shows a sign-in gate'
        with mock.patch.object(pages, '_read', side_effect=read), \
                mock.patch.object(state.session, 'check_waiting', return_value=None):
            with self.assertRaises(ToolError) as said:
                pages.read_article('news-d1')
        self.assertIn('The same story from other outlets: news-d3', str(said.exception))

    def test_a_check_waiting_for_the_user_lists_them(self):
        with mock.patch.object(pages, '_read', side_effect=ToolError('CAPTCHA shown: ...')), \
                mock.patch.object(state.session, 'check_waiting', return_value='CAPTCHA shown'):
            with self.assertRaises(ToolError) as said:
                pages.read_article('news-d1')
        self.assertIn('The same story from other outlets: news-d3 (The Verge', str(said.exception))

    def test_a_gate_lists_the_other_outlets(self):
        with mock.patch.object(pages, '_read', return_value='Title: x\nStatus: signin-gate - a sign-in gate'):
            self.assertIn('The same story from other outlets: news-d3', pages.read_article('news-d1'))
        with mock.patch.object(pages, '_read', return_value='Title: x\nStatus: ok'):
            self.assertEqual(pages.read_article('news-d1'), 'Title: x\nStatus: ok')

    def test_other_errors_stay_as_they_are(self):
        with mock.patch.object(pages, '_read', side_effect=ToolError('No article text found')):
            with self.assertRaises(ToolError) as said:
                pages.read_article('news-d1')
        self.assertEqual(str(said.exception), 'No article text found')

    def test_without_a_group_the_project_headlines_sharing_its_words(self):
        for record in self.session.results.values():
            record.pop('story_group')
        self.session.results['news-d4'] = news(4, '2026-12-20', 'Activists protest Meta AI glasses', 'BBC')
        self.assertEqual([r['id'] for r in same_story.others(self.session.results['news-d1'])], ['news-d3'])


class TestFirstReported(support.SessionTest):

    def test_late_coverage_is_marked(self):
        records = [news(1, '2026-12-21 06:00 UTC', 'Al Jazeera on Meta Muse Video 2 model', 'Al Jazeera'),
                   news(2, '2026-12-21 05:00 UTC', 'Meta Muse Video 2 model explained', 'Tech site')]
        group = {'records': records, 'words': set().union(*[story_dates.story_angles.key_words(r['title']) for r in records]),
                 'newest': '2026-12-21 06:00 UTC'}
        earlier = news(9, '2026-12-16 15:00 UTC', 'Meta unveils Muse Video 2 model', 'Meta Newsroom')
        with mock.patch.object(searches, 'news_records', return_value=[earlier]) as asked, \
                mock.patch.object(story_dates, 'period_start', return_value='2026-12-20'):
            self.assertEqual(story_dates.mark([group], 'past-24-hours', 5), '')
        self.assertEqual(asked.call_args[1]['time'], 'past-month')
        self.assertEqual(asked.call_args[0][0], 'Meta Muse Video 2')
        line = story_dates.when_line(group)
        self.assertIn('first reported 2026-12-16 15:00 (Meta Newsroom, news-d9), newest 2026-12-21 06:00', line)
        self.assertIn('late coverage, not new', line)

    def test_google_stopping_is_said(self):
        group = {'records': [news(1, '2026-12-21', 'Meta Muse Video 2 model', 'X')], 'words': {'meta', 'muse'},
                 'newest': '2026-12-21'}
        with mock.patch.object(searches, 'news_records', side_effect=ToolError('CAPTCHA shown')):
            said = story_dates.mark([group, dict(group)], 'past-7-days', 5)
        self.assertIn('First reports checked for 0 of the stories', said)


class TestTimeNames(unittest.TestCase):

    def test_both_names_everywhere(self):
        self.assertEqual(google_params.time_name('past-week'), 'past-7-days')
        self.assertEqual(google_params.time_name('past-7-days'), 'past-7-days')
        self.assertEqual(google_params.time_name('Past day'), 'past-24-hours')
        self.assertIsNone(google_params.time_name(None))
        self.assertEqual(searches.search_arguments(['time'], time='past-week')['time'], 'past-7-days')
        with self.assertRaises(ToolError):
            searches.search_arguments(['time'], time='last-decade')


class TestNoSpeech(unittest.TestCase):

    def test_whisper_on_music_is_not_speech(self):
        khmer = [(i, i + 1, '\u17d2\u17d2\u17d2') for i in range(10)]
        self.assertIn('no letter', timed_words.made_up(khmer))
        self.assertIn('repeated', timed_words.made_up([(i, i + 1, 'la') for i in range(20)]))
        words = [(i, i + 1, w) for i, w in enumerate('the council met on tuesday and agreed to wait'.split())]
        self.assertEqual(timed_words.made_up(words), '')

    def test_the_transcript_says_no_speech_found(self):
        data = {'source': '/p/harp.mp4', 'duration': 30, 'language': 'km', 'words': [], 'lines': [], 'model': 'small',
                'voice_check': True}
        self.assertIn('No speech found: the voice check found no voice in it', transcripts.transcript_text(data))


class TestProjectNamed(support.SessionTest):

    def test_a_project_carried_over_is_said(self):
        with mock.patch.object(self.session, 'project_source', 'the project used last'):
            self.assertIn('NOT chosen in this session', download.project_line())
        with mock.patch.object(self.session, 'project_source', 'chosen with set_project'):
            self.assertEqual(download.project_line(), 'Project: test (%s)' % os.path.join(self.tmp, 'test'))
