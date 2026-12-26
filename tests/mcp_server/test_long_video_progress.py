"""Long videos, what the person sees: progress of the whole file with its size and the time left, the sizes
in video_details, and a moment found in a site's captions before any download."""

import os
from unittest import mock

import pytest

pytest.importorskip('mcp')

from mcp.server.mcpserver.exceptions import ToolError  # noqa: E402

from cuttings.mcp_server import jobs, video_captions, video_info  # noqa: E402
from cuttings.mcp_server.saving import tracking, video_files  # noqa: E402
from cuttings.mcp_server.tools import download, transcribe  # noqa: E402
from tests.mcp_server.test_long_videos import ADDRESS, LongVideo  # noqa: E402
from tests.media.test_video_formats import talk  # noqa: E402
from tests.support import png_file, SessionTest  # noqa: E402


class TestProgressOfTheWholeFile(SessionTest):

    def test_the_time_left_comes_from_the_speed_so_far(self):
        with mock.patch.object(tracking.time, 'time', return_value=1010.0):
            text, facts = tracking.note('vid-1', 100e6, 500e6, 1000.0)
        self.assertEqual(text, 'vid-1: 20% of 500 MB, about 40 s left')
        self.assertEqual(facts, {'size_mb': 500.0, 'seconds_left': 40})
        self.assertEqual(tracking.time_left(400), 'about 7 min left')
        with mock.patch.object(tracking.time, 'time', return_value=1010.0):     # the first bytes say nothing
            self.assertEqual(tracking.note('vid-1', 1e3, 500e6, 1000.0)[0], 'vid-1: 0% of 500 MB')

    def test_a_card_gets_the_size_and_the_time_left(self):
        job = jobs.Job(['vid-1'], 'test')
        self.session.results['vid-1'] = {'id': 'vid-1', 'type': 'video', 'url': ADDRESS}
        tracking.Progress(job, 1).update('vid-1', 'vid-1: 20% of 500 MB, about 40 s left', size_mb=500.0, seconds_left=40)
        item = jobs.data(job)['items'][0]
        self.assertEqual((item['percent'], item['size_mb'], item['seconds_left']), (20, 500.0, 40))

    def test_a_part_shows_how_far_it_is(self):
        seen = []
        watch = tracking.PartWatch(self.tmp, {'bytes': 4e6}, 'vid-1', lambda text, **facts: seen.append(text))
        watch.look(0)
        with open(os.path.join(self.tmp, 'part.mp4'), 'wb') as f:
            f.write(b'x' * 1000000)
        watch.look(0)
        self.assertIn('finding the part in the video (about 4.0 MB to fetch)', seen[0])
        self.assertIn('vid-1: 25% of 4.0 MB', seen[1])

    def test_picture_then_sound_count_as_one_download(self):
        job = jobs.Job(['vid-1'], 'test')
        hook = tracking.video_progress(job, 'vid-1', expected={'bytes': 500e6, 'streams': 2})
        hook({'status': 'downloading', 'filename': 'v', 'downloaded_bytes': 125e6, 'total_bytes': 400e6})
        self.assertEqual(job.progress, 'vid-1: 25% of 500 MB')
        hook({'status': 'finished', 'filename': 'v', 'downloaded_bytes': 400e6, 'total_bytes': 400e6})
        self.assertEqual(job.progress, 'vid-1: 80% of 500 MB')
        hook({'status': 'downloading', 'filename': 'a', 'downloaded_bytes': 50e6, 'total_bytes': 100e6})
        self.assertEqual(job.progress, 'vid-1: 90% of 500 MB')
        hook({'status': 'finished', 'filename': 'a', 'downloaded_bytes': 100e6, 'total_bytes': 100e6})
        self.assertIn('finishing', job.progress)


class TestDetails(SessionTest):

    def test_the_sizes_at_each_height(self):
        found = video_info.summary(talk(), 1080)
        self.assertEqual([(row['height'], row['size_mb']) for row in found['sizes']],
                         [(360, 260.0), (720, 510.0), (1080, 755.0)])
        self.assertEqual(video_info.sizes_line(found), 'a download at each height (max_height): 360p 260 MB (AV1), '
                                                       '720p 510 MB (AV1), 1080p 755 MB (AV1)')

    def test_one_size_needs_no_list(self):
        info = {'formats': [{'vcodec': 'avc1', 'acodec': 'mp4a', 'width': 640, 'height': 360, 'filesize': 9000000}]}
        self.assertIsNone(video_info.sizes_line(video_info.summary(info, 1080)))


class TestMomentFromCaptions(LongVideo):

    WORDS = [(3600.0 + n, 3601.0 + n, word) for n, word in
             enumerate('and that is why we chose to do it this way in the end'.split())]

    def read(self):
        found = {'words': self.WORDS, 'language': 'en', 'kind': 'automatic', 'seconds': 6627}
        return mock.patch.object(video_captions, 'read', return_value=found)

    def test_a_video_not_downloaded_is_searched_in_its_captions(self):
        with self.read(), mock.patch.object(transcribe.project_videos, 'video_path',
                                            side_effect=ToolError('not downloaded yet')):
            reply = transcribe.find_moment('vid-1', 'why we chose to do it')[0]
        self.assertIn("Found in the captions of vid-1 (the site's speech recognition, en; not downloaded, 1:50:27 long)", reply)
        self.assertIn('3603.0 s - 3609.0 s', reply)
        self.assertIn("download(['vid-1'], start=3600, end=3612)", reply)

    def test_a_phrase_the_captions_do_not_hold(self):
        with self.read(), mock.patch.object(transcribe.project_videos, 'video_path', side_effect=ToolError('no')):
            self.assertIn('was not found in the captions of vid-1', transcribe.find_moment('vid-1', 'quarterly revenue fell')[0])

    def test_the_words_said_give_the_clip_in_one_call(self):
        with self.read(), self.site():
            reply = download.download(['vid-1'], said='why we chose to do it')
        self.assertEqual(self.calls[0]['part'], (3600.0, 3612.0))
        self.assertIn('Found "why we chose to do it" at 1:00:03 in the captions of vid-1 (match 100%); taking 1:00:00 '
                      'to 1:00:12.', reply)
        self.assertIn('12 seconds of the video, from 1:00:00 to 1:00:12', reply)

    def test_words_the_captions_do_not_hold_download_nothing(self):
        with self.read(), self.site(), self.assertRaisesRegex(ToolError, 'Nothing was downloaded'):
            download.download(['vid-1'], said='quarterly revenue fell')
        self.assertEqual(self.calls, [])

    def test_said_is_for_one_video_and_not_with_times(self):
        with self.read():
            for arguments in ({'ids': ['vid-1', 'vid-2'], 'said': 'x y'}, {'ids': ['vid-1'], 'said': 'x y', 'start': 5}):
                with self.assertRaises(ToolError):
                    download.download(**arguments)

    def test_a_downloaded_video_keeps_its_own_error(self):
        saved = png_file(os.path.join(self.tmp, 'v.mp4'), 4, 4)
        self.session.results['vid-1']['file'] = saved
        self.assertIsNone(video_captions.not_downloaded('vid-1'))
        self.assertIsNone(video_captions.not_downloaded('img-9'))
        self.assertIs(video_captions.not_downloaded(ADDRESS + '&t=1') is None, False)

    def test_the_same_part_twice_in_one_call_is_one_download(self):
        self.assertEqual(video_files.claim_key(ADDRESS, (1.0, 2.0)), 'youtube:aaaaaaaaaaa#1.0-2.0')
        self.assertEqual(video_files.claim_key(ADDRESS), 'youtube:aaaaaaaaaaa')
