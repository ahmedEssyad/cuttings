"""Long videos: the size is checked before fetching and said as a fact, a part can be fetched alone, the
progress counts picture and sound, and find_moment reads a site's captions before any download."""

import os
import sys
from unittest import mock

import pytest

pytest.importorskip('mcp')

from mcp.server.mcpserver.exceptions import ToolError  # noqa: E402

from cuttings.mcp_server import jobs, safety, state  # noqa: E402
from cuttings.mcp_server.saving import batch, video_limits  # noqa: E402
from cuttings.mcp_server.tools import download  # noqa: E402
from cuttings.search.videos import client  # noqa: E402
from tests.media.test_video_formats import talk  # noqa: E402
from tests.support import png_file, SessionTest  # noqa: E402

ADDRESS = 'https://www.youtube.com/watch?v=aaaaaaaaaaa'


class LongVideo(SessionTest):

    def setUp(self):
        super().setUp()
        self.session.results['vid-1'] = {'id': 'vid-1', 'type': 'video', 'url': ADDRESS, 'title': 'A long talk',
                                         'site': 'YouTube'}
        allowed = mock.patch.object(safety, 'url_problem', return_value=None)
        allowed.start()
        self.addCleanup(allowed.stop)
        self.calls = []

    def site(self, info=None, write=True):
        """download_video in place of yt-dlp: asks `before` as yt-dlp does once the formats are chosen."""
        def download_video(this, url, folder, number, max_height, proxy, title, max_filesize=None, progress_hook=None,
                           cookie_provider=None, part=None, before=None):
            self.calls.append({'part': part, 'max_filesize': max_filesize, 'height': max_height})
            chosen = info or talk()
            if not info:        # the site gives the largest picture up to the height asked for, with the sound
                pictures = [f for f in chosen['formats'] if f.get('height') and f['vcodec'].startswith('av01')]
                chosen['requested_formats'] = [[f for f in pictures if f['height'] <= max_height][-1], chosen['formats'][0]]
            why = before(chosen, None)
            if why:
                return 'refused', why, None
            this.last_info = {}
            return 'success', 'Completed', png_file(os.path.join(folder, '%d.talk.mp4' % number), 4, 4)
        return mock.patch.object(client.VideoSearch, 'download_video', autospec=True, side_effect=download_video)


class TestSizeBeforeDownload(LongVideo):

    def test_over_the_limit_the_best_size_that_fits_is_saved_and_said(self):
        with self.site():
            line = batch.download_items(['vid-1'], 1080, 600)[0]
        self.assertEqual([call['height'] for call in self.calls], [1080, 720])
        self.assertIn('vid-1: saved', line)
        self.assertIn('at 720p: the 1080p version is 755 MB, more than the 600 MB limit. For 1080p, raise the limit: '
                      'max_size_mb=800', line)
        self.assertNotIn('not_saved', self.session.results['vid-1'])
        self.assertEqual(self.manifest()[0]['fitted_to_limit'],
                         {'height': 720, 'asked_height': 1080, 'asked_mb': 755.0, 'limit_mb': 600})

    def test_when_no_size_fits_it_is_refused_in_plain_words(self):
        with self.site():
            line = batch.download_items(['vid-1'], 1080, 100)[0]
        self.assertEqual(line, "vid-1: not saved - too big: it is 755 MB at 1080p, the limit is 100 MB, and no smaller "
                               "size of it fits. Nothing was downloaded. Raise the limit (max_size_mb=800), or take only "
                               "a part of it (start and end, or said='words spoken in it').")
        self.assertEqual(len(self.calls), 1)
        facts = self.session.results['vid-1']['not_saved']
        self.assertEqual((facts['reason'], facts['size_mb'], facts['limit_mb'], facts['height']),
                         ('too_large', 755.0, 100, 1080))
        self.assertEqual([row['height'] for row in facts['sizes']], [360, 720, 1080])

    def test_under_the_limit_is_saved_and_the_refusal_forgotten(self):
        self.session.results['vid-1']['not_saved'] = {'reason': 'too_large'}
        with self.site():
            line = batch.download_items(['vid-1'], 1080, 2000)[0]
        self.assertIn('vid-1: saved', line)
        self.assertNotIn('not_saved', self.session.results['vid-1'])

    def test_a_size_the_site_does_not_say_passes_the_check(self):
        info = talk()
        info.update(duration=None, requested_formats=[{'vcodec': 'avc1', 'acodec': 'mp4a', 'width': 640, 'height': 360}])
        with self.site(info):
            self.assertIn('saved', batch.download_items(['vid-1'], 1080, 1)[0])

    def test_the_default_limit_takes_a_two_hour_talk(self):
        with self.site():
            self.assertIn('vid-1: saved', download.download(['vid-1']))

    def test_the_reply_as_data_has_the_reason_and_the_sizes(self):
        with self.site():
            download.download(['vid-1'], max_size_mb=100)
        item = state.current_call.data['items'][0]
        self.assertEqual((item['saved'], item['reason'], item['size_mb'], item['limit_mb']), (False, 'too_large', 755.0, 100))
        self.assertEqual(item['sizes'][1]['size_mb'], 510.0)

    def test_a_job_says_it_too(self):
        job = jobs.Job(['vid-1'], 'test')
        with self.site():
            job.lines = batch.download_items(job.ids, 1080, 100, job)
        item = jobs.data(job)['items'][0]
        self.assertEqual((item['state'], item['reason'], item['height']), ('not saved', 'too_large', 1080))

    def test_a_file_found_too_large_while_fetching_is_said_as_that(self):
        def download_video(this, *args, **kwargs):
            return 'too_large', 'Could not download x: a file of it is 700 MB, over the limit of 500 MB', None
        with mock.patch.object(client.VideoSearch, 'download_video', autospec=True, side_effect=download_video):
            line = batch.download_items(['vid-1'], 1080, 500)[0]
        self.assertIn('700 MB, over the limit of 500 MB; nothing was kept', line)
        self.assertEqual(self.session.results['vid-1']['not_saved']['reason'], 'too_large')

    def test_a_site_failure_is_not_a_size_refusal(self):
        def download_video(this, *args, **kwargs):
            return 'fail', 'Could not download x: HTTP Error 404', None
        with mock.patch.object(client.VideoSearch, 'download_video', autospec=True, side_effect=download_video):
            batch.download_items(['vid-1'], 1080, 500)
        self.assertEqual(self.session.results['vid-1']['not_saved'], {'reason': 'failed'})


class TestPart(LongVideo):

    def test_start_and_end_fetch_only_that_part(self):
        with self.site():
            reply = download.download(['vid-1'], start='1:00:00', end='1:00:20', max_size_mb=500)
        self.assertEqual(self.calls[0]['part'], (3600.0, 3620.0))
        self.assertIn('20 seconds of the video, from 1:00:00 to 1:00:20, at full quality', reply)
        self.assertIn('0:00 in this file is 1:00:00 in the video', reply)
        entry = self.manifest()[0]
        self.assertEqual(entry['part'], {'start': 3600.0, 'end': 3620.0, 'video_duration': None, 'video_seconds': 6627})
        self.assertEqual((entry['duration'], entry['duration_seconds']), ('0:20', 20.0))

    def test_a_part_over_the_limit_is_refused_as_a_part(self):
        with self.site():
            line = batch.download_items(['vid-1'], 1080, 50, part=(0.0, 3313.5))[0]
        self.assertIn('that part (0:00-55:14) is about 378 MB at 1080p, the limit is 50 MB', line)
        self.assertIn('take a shorter part', line)
        self.assertFalse(self.session.results['vid-1']['not_saved']['size_exact'])

    def test_a_part_is_not_the_video(self):
        with self.site():
            download.download(['vid-1'], start=10, end=20)
            again = download.download(['vid-1'], start=12, end=18)
            whole = download.download(['vid-1'])
            after = download.download(['vid-1'], start=12, end=18)
        self.assertIn('that part is already in the project', again)
        self.assertIn('it holds 0:10 to 0:20 of the video; 0:00 in this file is 0:10 in the video', again)
        self.assertIn('vid-1: saved', whole)
        self.assertIn('the whole video is already in the project', after)
        self.assertEqual(len(self.calls), 2)

    def test_two_parts_of_one_video_are_two_files(self):
        with self.site():
            download.download(['vid-1'], start=10, end=20)
            other = download.download(['vid-1'], start=100, end=120)
        self.assertIn('saved', other)
        self.assertEqual(len(self.manifest()), 2)

    def test_times_that_make_no_part_are_refused(self):
        for start, end in ((20, 10), ('soon', None), (5, 5)):
            with self.assertRaises(ToolError):
                download.download(['vid-1'], start=start, end=end)

    def test_from_a_time_to_the_end(self):
        self.assertEqual(video_limits.part_of('1:30', None), (90.0, None))
        self.assertEqual(video_limits.part_text((90.0, None), 6627), '1:30-1:50:27')
        self.assertIsNone(video_limits.part_of(None, None))

    def test_the_part_reaches_yt_dlp_as_a_range_and_names_the_file(self):
        fake = mock.MagicMock()
        fake.YoutubeDL.return_value.__enter__.return_value.extract_info.return_value = {}
        with mock.patch.dict(sys.modules, {'yt_dlp': fake}):
            client.VideoSearch().download_video(ADDRESS, 'out', 1, 1080, None, 'Talk', part=(3600.0, 3620.0))
        options = fake.YoutubeDL.call_args[0][0]
        fake.utils.download_range_func.assert_called_once_with(None, [(3600.0, 3620.0)])
        self.assertIn('1.Talk (60m00-60m20) [', options['outtmpl'])
        self.assertNotIn('force_keyframes_at_cuts', options)        # copied as it is: full quality


class TestWhatYtDlpSays(LongVideo):

    def run_with(self, said, before=None):
        fake = mock.MagicMock()

        def extract(url, download=True):
            options = fake.YoutubeDL.call_args[0][0]
            for message in said:
                options['logger'].debug(message)
            if before:
                options['match_filter'](talk(), incomplete=False)
            return {'requested_downloads': [{'filepath': '/nonexistent/1.talk.mp4'}]}
        fake.YoutubeDL.return_value.__enter__.return_value.extract_info.side_effect = extract
        with mock.patch.dict(sys.modules, {'yt_dlp': fake}):
            return client.VideoSearch().download_video(ADDRESS, 'out', 1, 1080, None, 'Talk', before=before,
                                                                max_filesize=500 * 1024 * 1024)

    def test_its_own_limit_is_reported_with_the_sizes(self):
        status, message, _ = self.run_with(['[download] File is larger than max-filesize (700000000 bytes > '
                                            '524288000 bytes). Aborting.'])
        self.assertEqual(status, 'too_large')
        self.assertIn('a file of it is 700 MB, over the limit of 524 MB', message)

    def test_a_refusal_before_fetching(self):
        status, message, path = self.run_with([], before=lambda info, ydl: 'not saved - too heavy')
        self.assertEqual((status, message, path), ('refused', 'not saved - too heavy', None))
