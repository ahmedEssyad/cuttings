"""Results for a page of cards: kept in the project, with thumbnails, as data, after a restart too."""

import os
from unittest import mock

import pytest

pytest.importorskip('mcp')
pytest.importorskip('PIL')

from mcp.server.mcpserver.exceptions import ToolError  # noqa: E402
from PIL import Image as PILImage  # noqa: E402

from cuttings.mcp_server import app, jobs, result_cards, result_store, state, video_info  # noqa: E402
from cuttings.mcp_server.saving import batch  # noqa: E402
from cuttings.mcp_server.tools import results as results_tools, search  # noqa: E402
from cuttings.media import rights  # noqa: E402
from cuttings.search.images import listed_results  # noqa: E402
from cuttings.search.news import client as news_client  # noqa: E402
from tests.support import png_file, SessionTest  # noqa: E402


def listed(number, title='A lake at dawn'):
    return ('[0,"id%d",["https://encrypted-tbn0.gstatic.com/images?q\\u003dtbn:t%d",180,240],'
            '["https://pictures.example/p%d.jpg",900,1200],null,0,"rgb(1,2,3)",null,0,'
            '{"2000":[null,"www.site.example","63KB"],"2003":[null,"x","https://www.site.example/story-%d",'
            '"%s [%d] \\u0026 more",null,0,null,null,null,0,null,null,"Site Name",null,null,null,null,'
            '"www.site.example"]}]' % (number, number, number, number, title, number))


def decode(text):
    return text.encode().decode('unicode_escape')


class TestListedPictures:

    def test_every_picture_has_its_page_title_size_and_thumbnail(self):
        page = 'x' + listed(1) + ',' + listed(2) + ',' + listed(1) + 'y'
        found = listed_results.candidates(page, decode)
        assert [c['image_link'] for c in found] == ['https://pictures.example/p1.jpg', 'https://pictures.example/p2.jpg']
        first = found[0]
        assert first['image_source'] == 'https://www.site.example/story-1'
        assert first['image_description'] == 'A lake at dawn [1] & more'
        assert (first['image_width'], first['image_height']) == (1200, 900)
        assert first['image_host'] == 'www.site.example' and first['image_site_name'] == 'Site Name'
        assert first['image_thumbnail_url'] == 'https://encrypted-tbn0.gstatic.com/images?q=tbn:t1'

    def test_a_page_without_the_list_gives_nothing(self):
        assert listed_results.candidates('<html>["https://a.example/p.jpg"]</html>', decode) == []


class TestStore(SessionTest):

    def record(self, **fields):
        record = dict({'type': 'image', 'url': 'https://pictures.example/a.jpg', 'page': 'https://site.example/a',
                       'site': 'site.example', 'title': 'A boat on the lake', 'width': 1200, 'height': 900,
                       'license_hint': 'unknown - check before use'}, **fields)
        self.session.new_id('img' if record['type'] == 'image' else 'vid' if record['type'] == 'video' else 'news', record)
        return record

    def restart(self):
        self.session.results, self.session.counters, self.session.tag = {}, {}, 'zz'

    def test_an_id_still_works_after_a_restart(self):
        self.session.tag = 'ab'
        record = self.record(cached_file='/tmp/gone.part')
        result_store.save_thumbnail(record, PILImage.new('RGB', (900, 600), 'blue'))
        result_store.keep([record])
        self.restart()
        back = self.session.result('img-ab1')
        self.assertEqual(back['url'], 'https://pictures.example/a.jpg')
        self.assertNotIn('cached_file', back)
        self.assertTrue(os.path.isfile(back['thumbnail']))
        self.assertEqual(os.path.basename(back['thumbnail']), 'img-ab1.jpg')
        with PILImage.open(back['thumbnail']) as small:
            self.assertEqual(max(small.size), result_store.THUMB_SIDE)

    def test_a_result_is_found_by_its_address_or_its_page(self):
        result_store.keep([self.record()])
        self.restart()
        self.assertEqual(self.session.result('https://site.example/a')['title'], 'A boat on the lake')
        self.assertEqual(self.session.result('https://pictures.example/a.jpg/')['title'], 'A boat on the lake')

    def test_an_id_no_project_holds_is_refused(self):
        with self.assertRaises(ToolError) as raised:
            self.session.result('img-qq9')
        self.assertIn('search again', str(raised.exception))

    def test_an_address_no_search_gave_becomes_a_result(self):
        picture, _ = result_store.from_address('https://pictures.example/new.PNG?w=2')
        video, _ = result_store.from_address('https://videos.example/watch/77')
        self.assertEqual((picture['type'], video['type']), ('image', 'video'))
        refused, why = result_store.from_address('http://127.0.0.1/x.jpg')
        self.assertIsNone(refused)
        self.assertTrue(why)

    def test_download_takes_an_address(self):
        def fetch_to_file(url, folder, **kwargs):
            os.makedirs(folder, exist_ok=True)
            return 'success', '', png_file(os.path.join(folder, 'new.part'), 64, 48)
        with mock.patch.object(self.session.images, 'fetch_to_file', side_effect=fetch_to_file):
            lines = batch.download_items(['https://pictures.example/new.png'], 720, 500)
        self.assertIn(': saved ', lines[0])
        self.assertEqual(self.manifest()[0]['source_url'], 'https://pictures.example/new.png')

    def test_fields_of_a_card(self):
        news = self.record(type='news', link='https://www.google.com/goto?url=abc', source='The Outlet',
                           snippet='Words.', published='2026-12-01 08:00 UTC', age='2 hours ago')
        video = self.record(type='video', url='https://videos.example/watch/1', channel='A channel', duration='0:31')
        card = result_store.public(news)
        self.assertEqual((card['kind'], card['source'], card['rights']), ('news', 'The Outlet', 'permission'))
        self.assertTrue(card['address_pending'])
        self.assertNotIn('page', card)                      # Google has not said yet where it is
        card = result_store.public(video)
        self.assertEqual((card['page'], card['url'], card['duration']), ('https://videos.example/watch/1',) * 2 + ('0:31',))
        card = result_store.public(self.record())
        self.assertEqual((card['page'], card['url']), ('https://site.example/a', 'https://pictures.example/a.jpg'))

    def test_searches_are_recorded_and_more_leaves_out_what_was_given(self):
        asked = {'query': 'lake', 'limit': 5, 'color': None, 'time': 'past-month'}
        first = self.record()
        search = result_store.log_search('search_images', asked, [first])
        self.assertEqual(first['search'], search)
        entry = result_store.searches()[-1]
        self.assertEqual(entry['arguments'], {'query': 'lake', 'limit': 5, 'time': 'past-month'})
        candidates = [{'image_link': 'https://pictures.example/a.jpg'}, {'image_link': 'https://pictures.example/b.jpg'}]
        fresh, given = result_cards.left_out(candidates, 'search_images', dict(asked, limit=20, more=True))
        self.assertEqual(([c['image_link'] for c in fresh], given), (['https://pictures.example/b.jpg'], 1))
        other, _ = result_cards.left_out(candidates, 'search_images', dict(asked, time='past-year'))
        self.assertEqual(len(other), 2)                     # other filters: another search

    def test_results_and_history_tools(self):
        search_id = result_store.log_search('search_images', {'query': 'lake'}, [self.record()])
        result_store.log_search('search_videos', {'query': 'lake', 'short': True},
                                [self.record(type='video', url='https://videos.example/watch/1')])
        self.assertIn('2 result(s) kept', results_tools.results())
        self.assertIn('1 result(s) kept', results_tools.results(kind='video'))
        self.assertIn('1 result(s) kept', results_tools.results(search=search_id))
        self.assertEqual(state.current_call.data['results'][0]['kind'], 'image')
        history = results_tools.search_history()
        self.assertIn("search_videos('lake', short=True)", history)
        with self.assertRaises(ToolError):
            results_tools.results(search='s-none')


class TestSearchGivesCards(SessionTest):

    def candidates(self, count):
        return [{'image_link': 'https://s%d.org/p%d.png' % (i % 7, i), 'image_format': 'png',
                 'image_source': 'https://s%d.org/page%d' % (i % 7, i), 'image_description': 'Picture number %d' % i,
                 'image_thumbnail_url': 'https://encrypted-tbn0.gstatic.com/images?q=tbn:%d' % i} for i in range(count)]

    def run_search(self, **options):
        def fetch_to_file(url, folder, **kwargs):
            number = int(url.split('/p')[-1].split('.')[0])
            os.makedirs(folder, exist_ok=True)
            return 'success', '', png_file(os.path.join(folder, 'p%d.part' % number), 30 + number, 20 + number,
                                           color=(number * 4 % 256, number * 9 % 256, number * 13 % 256))
        with mock.patch.object(self.session, 'open_google', return_value=mock.Mock(page_source='')), \
                mock.patch.object(self.session.images, 'scroll_results'), \
                mock.patch.object(self.session.images, '_get_candidates', return_value=self.candidates(30)), \
                mock.patch.object(self.session.images, 'fetch_to_file', side_effect=fetch_to_file):
            return search.search_images('lake', **options)

    def test_every_picture_has_page_title_and_a_kept_thumbnail(self):
        content = self.run_search(limit=4)
        self.assertIn('page: https://s0.org/page0', content[0])
        cards = state.current_call.data['results']
        self.assertEqual(len(cards), 4)
        self.assertEqual(cards[0]['page'], 'https://s0.org/page0')
        self.assertEqual(cards[0]['title'], 'Picture number 0')
        self.assertTrue(os.path.isfile(cards[0]['thumbnail']))
        self.assertEqual(os.path.dirname(cards[0]['thumbnail']), os.path.join(self.tmp, 'test', 'thumbs'))
        self.assertEqual(cards[0]['thumbnail_url'], 'https://encrypted-tbn0.gstatic.com/images?q=tbn:0')

    def test_more_gives_the_next_pictures(self):
        self.run_search(limit=4)
        first = [card['url'] for card in state.current_call.data['results']]
        content = self.run_search(limit=4, more=True)
        again = [card['url'] for card in state.current_call.data['results']]
        self.assertIn('4 more images', content[0])
        self.assertFalse(set(first) & set(again))
        self.assertEqual(len(result_store.searches()), 2)


class TestDataOnRequest(SessionTest):

    def test_a_reply_carries_its_data_only_when_asked(self):
        def results():
            app.data('results', count=2, tall=(1, 2))
            return 'two results'
        call = app._with_data(results)
        self.assertEqual(call(), 'two results')
        reply = call(data=True)
        self.assertEqual(reply.structured_content, {'count': 2, 'tall': [1, 2], 'tool': 'results'})
        self.assertEqual(reply.content[0].text, 'two results')

    def test_a_tool_without_data_is_left_alone(self):
        def set_project():
            return 'ok'
        self.assertIs(app._with_data(set_project), set_project)

    def test_a_job_as_data_has_each_item(self):
        job = jobs.Job(['img-1', 'vid-2', 'vid-3'], 'test')
        job.id = 'job-1'
        job.items['vid-2'] = {'state': 'running', 'percent': 45, 'note': 'vid-2: 45% of 120 MB'}
        self.session.results['img-1'] = {'file': '/p/images/1.a.jpg'}
        job.lines = ['img-1: saved /p/images/1.a.jpg (64x48, landscape)']
        items = dict((item['id'], item) for item in jobs.data(job)['items'])
        self.assertEqual((items['img-1']['state'], items['img-1']['percent'], items['img-1']['file']),
                         ('saved', 100, '/p/images/1.a.jpg'))
        self.assertEqual((items['vid-2']['state'], items['vid-2']['percent']), ('running', 45))
        self.assertEqual(items['vid-3']['state'], 'waiting')


class TestRightsAndDetails:

    def test_one_label_from_what_the_licence_says(self):
        assert rights.label({'license': 'CC0'}) == 'free'
        assert rights.label({'license_hint': 'Public domain'}) == 'free'
        assert rights.label({'license': 'CC BY-SA 4.0'}) == 'credit'
        assert rights.label({'type': 'video', 'license_hint': 'standard YouTube licence: the creator keeps the rights'}) == 'permission'
        assert rights.label({'type': 'image', 'license_hint': 'unknown - check before use'}) == 'unknown'
        assert rights.label({'type': 'news'}) == 'permission'

    def info(self, **fields):
        return dict({'title': 'A talk', 'uploader': 'A channel', 'duration': 201, 'upload_date': '20261130',
                     'thumbnail': 'https://i.example/t.jpg',
                     'formats': [{'vcodec': 'avc1', 'acodec': 'none', 'width': 1920, 'height': 1080},
                                 {'vcodec': 'avc1', 'acodec': 'none', 'width': 3840, 'height': 2160},
                                 {'vcodec': 'none', 'acodec': 'mp4a'}],
                     'requested_formats': [{'vcodec': 'avc1', 'acodec': 'none', 'width': 1920, 'height': 1080,
                                            'filesize': 80_000_000},
                                           {'vcodec': 'none', 'acodec': 'mp4a', 'filesize_approx': 4_000_000}]}, **fields)

    def test_what_a_download_would_give(self):
        found = video_info.summary(self.info(), 1080)
        assert (found['width'], found['height'], found['resolution']) == (1920, 1080, 1080)
        assert found['offered'] == [1080, 2160] and found['size_mb'] == 84.0 and found['size_exact'] is False
        assert found['sound'] is True and found['duration'] == '3:21' and found['published'] == '2026-11-30'
        line = video_info.line(found)
        assert '1920x1080' in line and 'about 84 MB' in line and 'with sound' in line and 'up to 2160p' in line

    def test_a_video_without_sound_says_so(self):
        silent = self.info(formats=[{'vcodec': 'avc1', 'acodec': 'none', 'width': 720, 'height': 1280}],
                           requested_formats=[{'vcodec': 'avc1', 'acodec': 'none', 'width': 720, 'height': 1280}])
        found = video_info.summary(silent, 1080)
        assert found['sound'] is False and found['resolution'] == 720 and found['size_mb'] is None
        assert 'NO SOUND' in video_info.line(found) and 'size not said' in video_info.line(found)


class TestCaptchaWaitOfZero(SessionTest):

    def test_news_search_does_not_wait_for_a_captcha_when_told_not_to(self):
        waits = []
        news = news_client.NewsSearch()
        with mock.patch.object(news.images, 'open_search_page', side_effect=lambda b, u, show, wait: waits.append(wait)):
            news.search_pages('https://www.google.com/search?q=x&tbm=nws', 5, {'show_browser': True, 'captcha_timeout': 0},
                              mock.Mock(), 1)
            news.search_pages('https://www.google.com/search?q=x&tbm=nws', 5, {'show_browser': True, 'captcha_timeout': None},
                              mock.Mock(), 1)
        self.assertEqual(waits, [0, 300])
