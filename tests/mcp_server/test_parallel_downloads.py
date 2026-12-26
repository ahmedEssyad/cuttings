"""Pictures and videos downloaded in parallel, numbered in order."""

import os
import threading
import time
import unittest
from unittest import mock

import pytest

pytest.importorskip('mcp')

from cuttings.mcp_server import config, imaging, jobs, safety  # noqa: E402
from cuttings.mcp_server.saving import batch, video_files  # noqa: E402
from cuttings.search.videos import client  # noqa: E402
from tests.support import png_file, SessionTest  # noqa: E402


class Concurrency(object):
    """Counts how many calls run at the same time (in total and per site)."""

    def __init__(self):
        self.lock, self.now, self.most, self.by_site, self.most_by_site = threading.Lock(), 0, 0, {}, {}

    def enter(self, site=''):
        with self.lock:
            self.now += 1
            self.most = max(self.most, self.now)
            self.by_site[site] = self.by_site.get(site, 0) + 1
            self.most_by_site[site] = max(self.most_by_site.get(site, 0), self.by_site[site])

    def leave(self, site=''):
        with self.lock:
            self.now -= 1
            self.by_site[site] -= 1


class TestPicturesInParallel(SessionTest):

    def add_picture(self, number, site='a.org', cached=False):
        record = {'id': 'img-%d' % number, 'type': 'image', 'url': 'https://%s/p%d/picture%d.png' % (site, number, number),
                  'format': 'png', 'query': 'q', 'title': 'picture %d' % number}
        if cached:
            record['cached_file'] = png_file(os.path.join(self.tmp, 'c%d.part' % number), 40 + number, 30)
        self.session.results[record['id']] = record
        return record['id']

    def fake_fetch(self, delays, seen):
        def fetch_to_file(url, folder, **kwargs):
            number = int(url.rsplit('picture', 1)[1].split('.')[0])
            site = url.split('/')[2]
            seen.enter(site)
            try:
                time.sleep(delays.get(number, 0.05))
            finally:
                seen.leave(site)
            os.makedirs(folder, exist_ok=True)
            # different sizes and colours, so no two pictures look the same
            path = os.path.join(folder, 'tmp%d.part' % number)
            png_file(path, 30 + 7 * number, 20 + 3 * number, color=(number * 20 % 256, number * 50 % 256, 90))
            return 'success', '', path
        return fetch_to_file

    def test_fetched_at_the_same_time_but_numbered_in_order(self):
        ids = [self.add_picture(n, site='site%d.org' % n) for n in range(1, 7)]
        seen = Concurrency()
        delays = {1: 0.4, 2: 0.3, 3: 0.2, 4: 0.1, 5: 0.05, 6: 0.01}  # the first ones finish last
        started = time.time()
        with mock.patch.object(self.session.images, 'fetch_to_file', side_effect=self.fake_fetch(delays, seen)):
            lines = batch.download_items(ids, 720, 500)
        self.assertLess(time.time() - started, 1.0)       # one after another: 1.1 s of waiting
        self.assertGreater(seen.most, 3)
        for number, line in enumerate(lines, 1):
            self.assertIn('img-%d: saved' % number, line)
            self.assertIn(os.path.join('images', '%d.picture%d.png' % (number, number)), line)
        self.assertEqual([e['id'] for e in self.manifest()], ids)

    def test_at_most_per_site_from_one_site(self):
        ids = [self.add_picture(n, site='upload.example.org') for n in range(1, 11)]
        seen = Concurrency()
        with mock.patch.object(self.session.images, 'fetch_to_file',
                               side_effect=self.fake_fetch({n: 0.1 for n in range(1, 11)}, seen)):
            batch.download_items(ids, 720, 500)
        self.assertLessEqual(seen.most_by_site['upload.example.org'], config.PER_SITE)
        self.assertGreater(seen.most_by_site['upload.example.org'], 1)

    def test_same_picture_twice_in_one_call_is_saved_once(self):
        first = self.add_picture(1, cached=True)
        second = self.add_picture(2)
        copy = os.path.join(self.tmp, 'copy.part')
        with open(self.session.results[first]['cached_file'], 'rb') as f, open(copy, 'wb') as out:
            out.write(f.read())
        with mock.patch.object(self.session.images, 'fetch_to_file', return_value=('success', '', copy)):
            lines = batch.download_items([first, second, first], 720, 500)
        self.assertIn('img-1: saved', lines[0])
        self.assertIn('img-2: not saved again - the same picture is already in the project', lines[1])
        self.assertIn('img-1: listed twice', lines[2])
        self.assertEqual(len(os.listdir(os.path.join(self.tmp, 'test', 'images'))), 1)

    def test_video_ready_copies_made_in_parallel_get_the_final_name(self):
        record_id = self.add_picture(1)
        big = os.path.join(self.tmp, 'big.part')
        png_file(big, 3000, 1000, color='blue')
        with mock.patch.object(self.session.images, 'fetch_to_file', return_value=('success', '', big)):
            lines = batch.download_items([record_id], 720, 500, max_px=1200)
        folder = os.path.join(self.tmp, 'test', 'images')
        self.assertEqual(sorted(os.listdir(folder)), ['1.picture1 (1200px).jpg', '1.picture1.png'])
        self.assertIn('video-ready: %s' % os.path.join(folder, '1.picture1 (1200px).jpg'), lines[1])
        self.assertEqual(self.manifest()[0]['video_ready'], os.path.join(folder, '1.picture1 (1200px).jpg'))
        self.assertEqual(os.listdir(os.path.join(self.tmp, 'test', '.cache')), [])

    def test_older_pictures_are_fingerprinted_once(self):
        old = png_file(os.path.join(self.session.project_dir('images'), '1.old.png'), 50, 50, color='green')
        self.session.change_manifest(lambda entries: [{'type': 'image', 'file': old}])
        ids = [self.add_picture(n, cached=True) for n in (2, 3, 4)]
        with mock.patch.object(imaging, 'fingerprint', wraps=imaging.fingerprint) as fingerprint:
            batch.download_items(ids, 720, 500)
            batch.download_items([self.add_picture(5, cached=True)], 720, 500)
        old_calls = [c for c in fingerprint.call_args_list if c.args[0] == old]
        self.assertEqual(len(old_calls), 1)


class TestVideosInParallel(SessionTest):

    def setUp(self):
        SessionTest.setUp(self)
        patcher = mock.patch.object(safety, 'url_problem', return_value=None)
        patcher.start()
        self.addCleanup(patcher.stop)

    def add_video(self, name, url=None):
        record_id = 'vid-%s' % name
        self.session.results[record_id] = {'id': record_id, 'type': 'video', 'title': name.upper(),
                                           'url': url or 'https://www.youtube.com/watch?v=%s' % (name * 11)[:11]}
        return record_id

    def test_videos_download_at_the_same_time(self):
        ids = [self.add_video(n) for n in 'abc']
        everyone = threading.Barrier(3, timeout=5)  # only passes when three downloads run together

        def download_video(this, url, folder, number, *args, **kwargs):
            everyone.wait()
            this.last_info = {}
            return 'success', 'Completed', png_file(os.path.join(folder, '%d.%s [x].mp4' % (number, url[-1])), 4, 4)

        with mock.patch.dict(os.environ, {'CUTTINGS_PARALLEL_VIDEOS': '3'}), \
                mock.patch.object(client.VideoSearch, 'download_video', autospec=True,
                                  side_effect=download_video):
            lines = batch.download_items(ids, 360, 500)
        self.assertEqual([line.split(':')[0] for line in lines], ids)      # in the order asked
        self.assertTrue(all(': saved' in line for line in lines), lines)
        folder = os.path.join(self.tmp, 'test', 'videos')
        self.assertEqual(sorted(os.listdir(folder)), ['1.a [x].mp4', '2.b [x].mp4', '3.c [x].mp4'])

    def test_failures_leave_no_gap_and_no_partial_files(self):
        ids = [self.add_video(n) for n in 'abc']

        def download_video(this, url, folder, number, *args, **kwargs):
            open(os.path.join(folder, '%d.%s.mp4.part' % (number, url[-1])), 'w').close()
            if url.endswith('a'):
                time.sleep(0.2)
                return 'fail', 'Could not download: 403', None
            this.last_info = {}
            return 'success', 'Completed', png_file(os.path.join(folder, '%d.%s.mp4' % (number, url[-1])), 4, 4)

        with mock.patch.object(client.VideoSearch, 'download_video', autospec=True,
                               side_effect=download_video):
            lines = batch.download_items(ids, 360, 500)
        self.assertIn('vid-a: Could not download: 403', lines[0])
        self.assertEqual(sorted(os.listdir(os.path.join(self.tmp, 'test', 'videos'))), ['1.b.mp4', '2.c.mp4'])

    def test_same_video_twice_in_one_call_is_downloaded_once(self):
        first = self.add_video('a', 'https://www.youtube.com/watch?v=bnkZlT1BWT8')
        second = self.add_video('b', 'https://youtu.be/bnkZlT1BWT8?si=share')

        def download_video(this, url, folder, number, *args, **kwargs):
            time.sleep(0.1)
            this.last_info = {}
            return 'success', 'Completed', png_file(os.path.join(folder, '%d.v.mp4' % number), 4, 4)

        with mock.patch.object(client.VideoSearch, 'download_video', autospec=True,
                               side_effect=download_video) as download:
            lines = batch.download_items([first, second], 360, 500)
        self.assertEqual(download.call_count, 1)
        self.assertIn('the same video as vid-a in this download', lines[1])

    def test_job_progress_shows_every_running_video(self):
        ids = [self.add_video(n) for n in 'ab']
        job = jobs.Job(ids, 'test')
        both = threading.Barrier(3, timeout=5)

        def download_video(this, url, folder, number, max_height, proxy, title, max_filesize=None,
                           progress_hook=None, cookie_provider=None, part=None, before=None):
            progress_hook({'status': 'downloading', 'downloaded_bytes': 5e6, 'total_bytes': 10e6})
            both.wait()   # both report, then the test reads the job's progress
            both.wait()
            this.last_info = {}
            return 'success', 'Completed', png_file(os.path.join(folder, '%d.%s.mp4' % (number, url[-1])), 4, 4)

        with mock.patch.object(client.VideoSearch, 'download_video', autospec=True,
                               side_effect=download_video):
            worker = threading.Thread(target=batch.download_items, args=(ids, 360, 500, job))
            worker.start()
            both.wait()
            progress = job.progress
            both.wait()
            worker.join(5)
        self.assertIn('0 of 2 done', progress)
        self.assertIn('vid-a: 50% of 10 MB', progress)
        self.assertIn('vid-b: 50% of 10 MB', progress)

    def test_videos_and_pictures_together(self):
        video = self.add_video('a')
        cached = png_file(os.path.join(self.tmp, 'c.part'), 40, 30)
        self.session.results['img-1'] = {'id': 'img-1', 'type': 'image', 'url': 'https://a.org/x/p.png',
                                         'format': 'png', 'query': 'q', 'cached_file': cached}

        def download_video(this, url, folder, number, *args, **kwargs):
            this.last_info = {}
            return 'success', 'Completed', png_file(os.path.join(folder, '%d.a.mp4' % number), 4, 4)

        with mock.patch.object(client.VideoSearch, 'download_video', autospec=True,
                               side_effect=download_video):
            lines = batch.download_items(['img-1', video, 'img-9', 'news-1'], 360, 500)
        self.assertEqual([line.split(':')[0] for line in lines], ['img-1', video, 'img-9', 'news-1'])
        self.assertIn('img-9: unknown id', lines[2])


class TestVideoKeys(unittest.TestCase):

    def test_query_that_names_the_video_is_kept(self):
        key = video_files.video_key
        self.assertNotEqual(key('https://www.facebook.com/watch?v=123'), key('https://www.facebook.com/watch?v=456'))
        self.assertEqual(key('https://www.facebook.com/watch?v=123'), key('https://m.facebook.com/watch/?v=123&mibextid=x'))
        self.assertEqual(key('https://youtu.be/bnkZlT1BWT8?si=a'), key('https://www.youtube.com/watch?v=bnkZlT1BWT8'))
        self.assertEqual(key('https://www.instagram.com/reel/AbC/?igsh=z'), key('https://instagram.com/reel/AbC'))
        self.assertNotEqual(key('https://www.instagram.com/reel/AbC/'), key('https://www.instagram.com/reel/abc/'))
        self.assertEqual(key('https://x.com/a/status/1?s=20&utm_source=t'), key('https://x.com/a/status/1'))
