"""YouTube refusals, cookies, and the details credits need."""

import os
import shutil
import tempfile
import unittest
from unittest import mock

import pytest

pytest.importorskip('mcp')
pytest.importorskip('PIL')

from cuttings.mcp_server import formatting, metadata, safety, state  # noqa: E402
from cuttings.mcp_server.saving import cookies  # noqa: E402
from cuttings.mcp_server.tools import download  # noqa: E402
from cuttings.search.videos import client as videos_client  # noqa: E402
from tests import support  # noqa: E402


class TestYoutubeRetry(unittest.TestCase):

    def test_403_retried_with_other_player_clients(self):
        import sys
        fake = mock.MagicMock()
        ydl = fake.YoutubeDL.return_value.__enter__.return_value
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp)
        saved = support.png_file(os.path.join(tmp, '1.clip.mp4'), 4, 4)
        ydl.extract_info.side_effect = [Exception('ERROR: unable to download video data: HTTP Error 403: Forbidden'),
                                        {'requested_downloads': [{'filepath': saved}]}]
        with mock.patch.dict(sys.modules, {'yt_dlp': fake}):
            status, message, path = videos_client.VideoSearch().download_video('https://youtu.be/bnkZlT1BWT8', tmp, 1)
        self.assertEqual(status, 'success')
        second_options = fake.YoutubeDL.call_args_list[1][0][0]
        self.assertEqual(second_options['extractor_args'], {'youtube': {'player_client': ['web_safari', 'ios', 'tv']}})

    def run_with(self, errors, provider):
        """download_video with yt-dlp raising errors first, then succeeding; options seen at each try."""
        import sys
        fake, seen = mock.MagicMock(), []
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp)
        saved = support.png_file(os.path.join(tmp, '1.clip.mp4'), 4, 4)

        def youtube_dl(options):
            seen.append(dict(options))
            return fake.instance
        fake.YoutubeDL.side_effect = youtube_dl
        fake.instance.__enter__.return_value.extract_info.side_effect = (
            [Exception(e) for e in errors] + [{'requested_downloads': [{'filepath': saved}]}])
        with mock.patch.dict(sys.modules, {'yt_dlp': fake}):
            result = videos_client.VideoSearch().download_video('https://youtu.be/x', tmp, 1, cookie_provider=provider)
        return result, seen

    def cookie_file(self):
        folder = tempfile.mkdtemp(prefix='cuttings-cookies-')
        path = os.path.join(folder, 'cookies.txt')
        open(path, 'w').close()
        self.files.append(path)
        return path

    def test_cookies_are_the_last_try_and_are_deleted(self):
        self.files = []
        forbidden = 'ERROR: unable to download video data: HTTP Error 403: Forbidden'
        (status, message, _), seen = self.run_with([forbidden, forbidden], self.cookie_file)
        self.assertEqual(status, 'success')
        self.assertIn("cookies of the tool's Chrome", message)
        self.assertNotIn('cookiefile', seen[0])
        self.assertIn('extractor_args', seen[1])                          # other player clients first
        self.assertEqual(seen[2]['cookiefile'], self.files[0])            # then the cookies
        self.assertNotIn('extractor_args', seen[2])                       # with clients that use cookies
        self.assertFalse(os.path.exists(os.path.dirname(self.files[0])))  # deleted afterwards

    def test_bot_check_goes_to_cookies_and_no_cookies_means_failure(self):
        self.files = []
        check = "ERROR: [youtube] x: Sign in to confirm you're not a bot. Use --cookies-from-browser"
        (status, _, _), seen = self.run_with([check], self.cookie_file)
        self.assertEqual((status, len(seen)), ('success', 2))
        (status, message, _), seen = self.run_with([check, 'unused'], lambda: None)  # switched off or none
        self.assertEqual(status, 'fail')
        self.assertIn('not a bot', message)
        self.files = []
        (status, _, _), seen = self.run_with(['ERROR: Video unavailable', 'unused'], self.cookie_file)
        self.assertEqual((status, self.files), ('fail', []))  # other errors do not touch cookies

    def test_cookies_file_holds_only_youtube_and_google_cookies(self):
        browser = mock.Mock()
        browser.execute_cdp_cmd.return_value = {'cookies': [
            {'domain': '.youtube.com', 'name': 'VISITOR_INFO1_LIVE', 'value': 'v1', 'path': '/', 'secure': True,
             'httpOnly': True, 'expires': 1900000000.5},
            {'domain': '.google.com', 'name': 'SOCS', 'value': 's', 'path': '/', 'secure': True, 'expires': -1},
            {'domain': '.bank.example', 'name': 'session', 'value': 'secret', 'path': '/'},
            {'domain': 'notyoutube.com', 'name': 'x', 'value': 'y', 'path': '/'}]}
        session = state.session
        with mock.patch.object(session, 'get_browser', return_value=browser), mock.patch.dict(os.environ, {'CUTTINGS_YTDLP_COOKIES': ''}):
            path = cookies.youtube_cookies()
        self.addCleanup(shutil.rmtree, os.path.dirname(path))
        text = open(path).read()
        self.assertEqual(oct(os.stat(path).st_mode & 0o777), '0o600')
        self.assertIn('#HttpOnly_.youtube.com\tTRUE\t/\tTRUE\t1900000000\tVISITOR_INFO1_LIVE\tv1', text)
        self.assertIn('.google.com\tTRUE\t/\tTRUE\t0\tSOCS\ts', text)
        self.assertNotIn('secret', text)
        self.assertNotIn('notyoutube', text)
        with mock.patch.dict(os.environ, {'CUTTINGS_YTDLP_COOKIES': '0'}):
            self.assertIsNone(cookies.youtube_cookies())
        self.assertTrue(cookies.is_youtube('https://m.youtube.com/watch?v=x'))
        self.assertFalse(cookies.is_youtube('https://www.facebook.com/reel/1'))

    def test_old_yt_dlp_is_mentioned(self):
        from cuttings.search.videos import client as gvd
        with mock.patch.object(gvd, 'yt_dlp_age_days', return_value=45):
            self.assertIn('45 days old', gvd.yt_dlp_update_hint())
        with mock.patch.object(gvd, 'yt_dlp_age_days', return_value=3):
            self.assertEqual(gvd.yt_dlp_update_hint(), '')


class TestCreditsDetails(support.SessionTest):

    def test_page_metadata(self):
        browser = mock.Mock()
        browser.execute_script.return_value = {'published': '2026-11-24T13:05:00Z', 'author': 'Jane Doe',
                                               'site': 'CNBC', 'title': 'Nvidia shares surge'}
        self.assertEqual(metadata.page_meta(browser), {'published': '2026-11-24', 'author': 'Jane Doe',
                                                           'site': 'CNBC', 'page_title': 'Nvidia shares surge',
                                                           'headline': '', 'publisher': ''})
        browser.execute_script.side_effect = Exception('page closed')
        self.assertEqual(metadata.page_meta(browser)['published'], '')

    def test_video_metadata_from_yt_dlp(self):
        meta = metadata.video_meta({'title': 'Anthropic Begins Trading on Nasdaq at $111.50', 'uploader': 'Bloomberg Television',
                                       'uploader_url': 'https://www.youtube.com/@markets', 'upload_date': '20261120',
                                       'license': 'Creative Commons Attribution license (reuse allowed)', 'duration': 151,
                                       'webpage_url': 'https://www.youtube.com/watch?v=bnkZlT1BWT8', 'extractor_key': 'Youtube',
                                       'id': 'bnkZlT1BWT8'})
        self.assertEqual(meta['published'], '2026-11-20')
        self.assertEqual(meta['channel'], 'Bloomberg Television')
        self.assertIn('Creative Commons', meta['license'])

    def test_video_manifest_entry_uses_the_site_details(self):
        self.session.results['vid-1'] = {'id': 'vid-1', 'type': 'video', 'url': 'https://www.youtube.com/watch?v=bnkZlT1BWT8',
                                         'title': 'Anthropic Begins Trading on Nasdaq ...', 'site': 'YouTube', 'channel': ''}
        folder = self.session.project_dir('videos')
        saved = support.png_file(os.path.join(folder, '1.video.mp4'), 4, 4)

        def download_video(this, url, folder, number, max_height, proxy, title, max_filesize=None, progress_hook=None,
                           cookie_provider=None, part=None, before=None):
            self.assertEqual(title, 'Anthropic Begins Trading on Nasdaq')  # no trailing "..."
            this.last_info = {'title': 'Anthropic Begins Trading on Nasdaq at $111.50', 'uploader': 'Bloomberg Television',
                              'upload_date': '20261120', 'license': 'Creative Commons Attribution license (reuse allowed)'}
            return 'success', 'Completed', saved

        with mock.patch.object(videos_client.VideoSearch, 'download_video', autospec=True, side_effect=download_video), \
                mock.patch.object(safety, 'url_problem', return_value=None):
            download.download(['vid-1'])
        entry = self.manifest()[0]
        self.assertEqual((entry['title'], entry['channel'], entry['published']),
                         ('Anthropic Begins Trading on Nasdaq at $111.50', 'Bloomberg Television', '2026-11-20'))
        self.assertIn('Creative Commons', entry['license_hint'])

    def test_youtube_default_licence_is_named(self):
        self.session.results['vid-1'] = {'id': 'vid-1', 'type': 'video', 'url': 'https://www.youtube.com/watch?v=x', 'title': 'X'}
        saved = support.png_file(os.path.join(self.session.project_dir('videos'), '1.X.mp4'), 4, 4)

        def download_video(this, *args, **kwargs):
            this.last_info = {'title': 'X', 'extractor_key': 'Youtube'}  # no licence field: the standard licence
            return 'success', 'Completed', saved

        with mock.patch.object(videos_client.VideoSearch, 'download_video', autospec=True, side_effect=download_video), \
                mock.patch.object(safety, 'url_problem', return_value=None):
            download.download(['vid-1'])
        self.assertIn('standard YouTube licence', self.manifest()[0]['license_hint'])

    def test_failed_download_gives_its_number_back(self):
        self.session.results['vid-1'] = {'id': 'vid-1', 'type': 'video', 'url': 'https://www.youtube.com/watch?v=a', 'title': 'A'}
        self.session.results['vid-2'] = {'id': 'vid-2', 'type': 'video', 'url': 'https://www.youtube.com/watch?v=b', 'title': 'B'}
        folder = self.session.project_dir('videos')

        def download_video(this, url, folder, number, *args, **kwargs):
            if url.endswith('=a'):
                return 'fail', 'Could not download: 403', None
            this.last_info = {}
            return 'success', 'Completed', support.png_file(os.path.join(folder, '%d.B.mp4' % number), 4, 4)

        with mock.patch.object(videos_client.VideoSearch, 'download_video', autospec=True, side_effect=download_video), \
                mock.patch.object(safety, 'url_problem', return_value=None):
            download.download(['vid-1', 'vid-2'])
        self.assertEqual(sorted(os.listdir(folder)), ['1.B.mp4'])  # not 2.B.mp4

    def test_names_are_cut_at_word_boundaries(self):
        name = formatting.shorten('Nvidia shares surged as much as 36% during the trading day on Monday', 40)
        self.assertEqual(name, 'Nvidia shares surged as much as 36%')
        self.assertEqual(formatting.shorten('short', 40), 'short')
        self.assertEqual(formatting.shorten('Bloomberg_Facebook_video_of_Anthropic_debut_on_the_Nasdaq_exchange', 60),
                         'Bloomberg_Facebook_video_of_Anthropic_debut_on_the_Nasdaq')  # underscores are word breaks too
