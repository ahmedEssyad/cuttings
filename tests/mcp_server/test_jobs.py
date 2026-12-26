"""Background jobs and browser access from several threads."""

import os
from unittest import mock

import pytest

from mcp.server.mcpserver.exceptions import ToolError

import time as _time

pytest.importorskip('mcp')
pytest.importorskip('PIL')

from cuttings.capture import page_shots  # noqa: E402
from cuttings.mcp_server import config, jobs, sessions  # noqa: E402
from cuttings.mcp_server.saving import batch, tracking  # noqa: E402
from cuttings.mcp_server.tools import browser as tools_browser, download, jobs as tools_jobs  # noqa: E402
from tests import support  # noqa: E402


class TestJobs(support.SessionTest):

    def wait_until_finished(self, job_id, seconds=5):
        import time
        deadline = time.time() + seconds
        while self.session.jobs[job_id].state == 'running' and time.time() < deadline:
            time.sleep(0.02)
        return self.session.jobs[job_id]

    def test_background_download_runs_and_reports(self):
        import threading
        release = threading.Event()

        def slow_download(ids, max_height, max_size_mb, job, include_flagged=False, max_px=None):
            job.progress = 'vid-1: 45% of 120 MB'
            release.wait(5)
            return ['vid-1: saved /p/videos/1.clip.mp4']

        with mock.patch.object(batch, 'download_items', side_effect=slow_download):
            started = download.download(['vid-1'], background=True)
            job_id = started.split()[1]
            self.assertTrue(job_id.startswith('job-'))
            import time
            time.sleep(0.1)
            self.assertIn('running - vid-1: 45% of 120 MB', tools_jobs.job_status(job_id))
            self.assertIn(job_id + '  running', tools_jobs.job_status())
            release.set()
            job = self.wait_until_finished(job_id)
        self.assertEqual(job.state, 'done')
        self.assertIn('vid-1: saved /p/videos/1.clip.mp4', tools_jobs.job_status(job_id))

    def test_cancel(self):
        import threading
        started = threading.Event()

        def cancellable(ids, max_height, max_size_mb, job, include_flagged=False, max_px=None):
            started.set()
            job.cancel.wait(5)
            return ['vid-1: cancelled']

        with mock.patch.object(batch, 'download_items', side_effect=cancellable):
            job_id = download.download(['vid-1'], background=True).split()[1]
            started.wait(5)
            self.assertIn('Stopping', tools_jobs.cancel_job(job_id))
            job = self.wait_until_finished(job_id)
        self.assertEqual(job.state, 'cancelled')
        self.assertIn('already cancelled', tools_jobs.cancel_job(job_id))
        with self.assertRaises(ToolError):
            tools_jobs.job_status('job-zz9')

    def test_failing_job_ends_as_failed(self):
        with mock.patch.object(batch, 'download_items', side_effect=RuntimeError('disk full')):
            job_id = download.download(['vid-1'], background=True).split()[1]
            job = self.wait_until_finished(job_id)
        self.assertEqual(job.state, 'failed')
        self.assertIn('failed: disk full', tools_jobs.job_status(job_id))

    def test_video_progress_hook(self):
        job = jobs.Job(['vid-1'], 'test')
        hook = tracking.video_progress(job, 'vid-1')
        hook({'status': 'downloading', 'downloaded_bytes': 54e6, 'total_bytes': 120e6})
        self.assertEqual(job.progress, 'vid-1: 45% of 120 MB')
        hook({'status': 'finished', 'downloaded_bytes': 120e6, 'total_bytes': 120e6})
        self.assertIn('downloaded, finishing', job.progress)
        job.cancel.set()
        with self.assertRaises(jobs.Cancelled):
            hook({'status': 'downloading', 'downloaded_bytes': 60e6, 'total_bytes': 120e6})


class TestBrowserAccess(support.SessionTest):

    def test_a_stuck_tool_does_not_block_others_forever(self):
        import threading
        held, release = threading.Event(), threading.Event()

        def stuck():
            with self.session.browser_lock():
                held.set()
                release.wait(5)

        threading.Thread(target=stuck, daemon=True).start()
        held.wait(5)
        with mock.patch.object(config, 'BROWSER_WAIT', 0.2):
            with self.assertRaises(ToolError) as raised:
                with self.session.browser_lock():
                    pass
        self.assertIn('browser(action="close")', str(raised.exception))
        # closing still works while the other tool holds Chrome
        browser = mock.Mock()
        self.session.browser = browser
        self.assertEqual(tools_browser.browser('close'), 'Chrome closed.')
        browser.quit.assert_called_once_with()
        release.set()

    def test_google_pages_are_spaced(self):
        sleeps = []
        with mock.patch.object(_time, 'sleep', side_effect=sleeps.append), \
                mock.patch.object(_time, 'time', side_effect=[100.0, 100.0, 100.5, 100.5]):
            self.session.last_google = 0.0
            self.session.pace_google()
            self.session.pace_google()
        self.assertEqual(sleeps, [1.5])

    def test_chrome_goes_through_the_guard(self):
        self.session.guard_address = '127.0.0.1:5555'
        self.addCleanup(setattr, self.session, 'guard_address', None)
        with mock.patch.object(self.session.images, 'start_browser', return_value=mock.Mock()) as start, \
                mock.patch.object(page_shots, 'set_screenshot_size'):
            self.session.get_browser()
        args, kwargs = start.call_args
        self.assertEqual(args[3], '127.0.0.1:5555')
        self.assertEqual(kwargs['extra_arguments'], ['--proxy-bypass-list=<-loopback>'])
        self.assertEqual(kwargs['extra_prefs']['webrtc.ip_handling_policy'], 'disable_non_proxied_udp')

    def test_guard_and_user_proxies(self):
        session = sessions.Session()
        session.proxy = 'socks5://127.0.0.1:1080'
        session.start_guard()
        self.assertIsNone(session.guard)
        self.assertIn('not an HTTP proxy', session.guard_note)
        session = sessions.Session()
        session.proxy = '127.0.0.1:8080'
        session.start_guard()
        self.addCleanup(session.guard.stop)
        self.assertEqual(session.guard.upstream, ('127.0.0.1', 8080))
        self.assertEqual(session.images.proxy, session.guard_address)
        self.assertEqual(session.download_proxy(), 'http://' + session.guard_address)


class TestJobsHardening(support.SessionTest):

    def test_job_files_stay_in_the_project_it_started_in(self):
        cache = support.png_file(os.path.join(self.tmp, 'cached.part'), 64, 64)
        self.session.results['img-1'] = {'id': 'img-1', 'type': 'image', 'url': 'https://x.org/a/board.png',
                                         'format': 'png', 'query': 'q', 'cached_file': cache}
        job = jobs.Job(['img-1'], 'first')
        self.session.project = 'second'  # Claude switched projects while the job waited
        lines = batch.download_items(job.ids, 720, 500, job)
        self.assertIn(os.path.join(self.tmp, 'first', 'images', '1.board.png'), lines[0])
        self.assertTrue(os.path.isfile(os.path.join(self.tmp, 'first', 'manifest.json')))
        self.assertFalse(os.path.exists(os.path.join(self.tmp, 'second', 'manifest.json')))

    def test_partial_video_files_are_removed(self):
        folder = self.session.project_dir('videos')
        names = ['3.clip [x].mp4.part', '3.clip [x].f137.mp4.part', '3.clip [x].mp4.ytdl',
                 '3.clip [x].mp4.part-Frag12', '2.other [y].mp4', '3.keep.txt']
        for name in names:
            open(os.path.join(folder, name), 'w').close()
        tracking._remove_partial_video(folder, 3)
        self.assertEqual(sorted(os.listdir(folder)), ['2.other [y].mp4', '3.keep.txt'])

    def test_number_of_jobs_is_limited(self):
        for i in range(config.MAX_ACTIVE_JOBS):
            job = jobs.Job(['vid-1'], 'test')
            job.id = 'job-%d' % i
            self.session.jobs[job.id] = job
        self.addCleanup(self.session.jobs.clear)
        with self.assertRaises(ToolError) as raised:
            download.download(['vid-1'], background=True)
        self.assertIn('already running', str(raised.exception))

    def test_caches_are_bounded(self):
        store = {}
        for i in range(config.KEEP_CACHED + 20):
            self.session.remember(store, i, i)
        self.assertEqual(len(store), config.KEEP_CACHED)
        self.assertNotIn(0, store)
        self.assertIn(config.KEEP_CACHED + 19, store)
