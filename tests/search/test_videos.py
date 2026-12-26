"""Offline tests for VideoSearch (Google Videos search + yt-dlp download)."""

import builtins
import json
import os
import shutil
import tempfile
import unittest
from unittest import mock

from cuttings.search import google_links
from cuttings.search.videos import client


class TestSearchUrl(unittest.TestCase):

    def setUp(self):
        self.videos = client.VideoSearch()

    def test_plain_search_uses_videos_tab(self):
        url = self.videos.build_search_url('jensen huang')
        self.assertEqual(url, 'https://www.google.com/search?q=jensen%20huang&udm=7')

    def test_filters(self):
        url = self.videos.build_search_url('cats', duration='short', time_filter='past-7-days', safe_search=True)
        self.assertIn('&tbs=dur:s,qdr:w', url)
        self.assertTrue(url.endswith('&safe=active'))

    def test_long_duration(self):
        self.assertIn('&tbs=dur:l', self.videos.build_search_url('cats', duration='long'))


class TestParseResults(unittest.TestCase):

    def test_rows_from_results_page(self):
        # text as read from a live results page
        rows = [{'title': 'NVIDIA GTC Berlin 2026 Keynote', 'url': 'https://www.youtube.com/watch?v=v-NGxyPjcrE',
                 'publisher': 'YouTube',
                 'text': 'NVIDIA GTC Berlin 2026 Keynote www.youtube.com › watch 1:31:59 Join NVIDIA founder'},
                {'title': 'Highlights', 'url': 'https://www.youtube.com/watch?v=rF1EsryCAwc',
                 'publisher': 'YouTube', 'text': 'Highlights www.youtube.com › watch 3:59 Europe is building'},
                {'title': 'No duration', 'url': 'https://example.com/v', 'publisher': '', 'text': 'No duration'}]
        results = client.VideoSearch().parse_results(rows)
        self.assertEqual(results[0], {'title': 'NVIDIA GTC Berlin 2026 Keynote',
                                      'url': 'https://www.youtube.com/watch?v=v-NGxyPjcrE',
                                      'site': 'YouTube', 'duration': '1:31:59', 'picture': ''})
        self.assertEqual(results[1]['duration'], '3:59')
        self.assertEqual(results[2]['duration'], '')


class TestDownloadVideo(unittest.TestCase):

    def test_missing_yt_dlp_gives_install_hint(self):
        real_import = builtins.__import__

        def fake_import(name, *args, **kwargs):
            if name == 'yt_dlp':
                raise ImportError(name)
            return real_import(name, *args, **kwargs)

        with mock.patch.object(builtins, '__import__', side_effect=fake_import):
            status, message, path = client.VideoSearch().download_video('https://x/v', '.', 1)
        self.assertEqual(status, 'fail')
        self.assertIn('pip install cuttings', message)
        self.assertIsNone(path)


class TestDownloadFlow(unittest.TestCase):

    RESULTS = [{'title': 'One', 'url': 'https://www.youtube.com/watch?v=aaaaaaaaaaa', 'site': 'YouTube', 'duration': '3:51'},
               {'title': 'Two', 'url': 'https://www.youtube.com/watch?v=bbbbbbbbbbb', 'site': 'YouTube', 'duration': '2:47'}]

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp)
        self.videos = client.VideoSearch()
        patcher = mock.patch.object(self.videos, 'search', return_value=[dict(r) for r in self.RESULTS])
        self.search = patcher.start()
        self.addCleanup(patcher.stop)
        # no real Chrome in unit tests
        self.browser = mock.Mock()
        patcher = mock.patch.object(self.videos.images, 'start_browser', return_value=self.browser)
        self.start_browser = patcher.start()
        self.addCleanup(patcher.stop)

    def saved_results(self, keyword='jensen huang'):
        with open(os.path.join(self.tmp, keyword, 'videos.json')) as f:
            return json.load(f)

    def test_links_only_saves_links_without_downloading(self):
        with mock.patch.object(self.videos, 'download_video') as download_video:
            paths, errors = self.videos.download({'keywords': 'jensen huang', 'limit': 2,
                                                  'links_only': True, 'output_directory': self.tmp})
        download_video.assert_not_called()
        self.assertEqual(errors, 0)
        self.assertEqual([r['url'] for r in self.saved_results()], [r['url'] for r in self.RESULTS])

    def test_downloads_each_result_and_counts_failures(self):
        outcomes = [('success', 'Completed Video ====> 1.One.mp4', '/videos/1.One.mp4'),
                    ('fail', 'Could not download: private video', None)]
        with mock.patch.object(self.videos, 'download_video', side_effect=outcomes) as download_video:
            paths, errors = self.videos.download({'keywords': 'jensen huang', 'limit': 2,
                                                  'output_directory': self.tmp, 'max_height': 360})
        self.assertEqual(download_video.call_count, 2)
        self.assertEqual(download_video.call_args_list[0][0][2:], (1, 360, None, 'One'))  # numbering, resolution, proxy, title
        self.assertEqual(paths, {'jensen huang': ['/videos/1.One.mp4']})
        self.assertEqual(errors, 1)
        self.assertEqual([r['file'] for r in self.saved_results()], ['/videos/1.One.mp4', None])

    def test_stops_after_missing_yt_dlp(self):
        missing = ('fail', 'yt-dlp is not installed, so videos cannot be downloaded.', None)
        with mock.patch.object(self.videos, 'download_video', return_value=missing) as download_video:
            self.videos.download({'keywords': 'jensen huang', 'limit': 2, 'output_directory': self.tmp})
        self.assertEqual(download_video.call_count, 1)

    def test_keyword_folder_name_is_sanitized(self):
        self.videos.download({'keywords': 'AC/DC live', 'limit': 2, 'links_only': True, 'output_directory': self.tmp})
        self.assertTrue(os.path.isfile(os.path.join(self.tmp, 'AC_DC live', 'videos.json')))


class TestShortVideos(unittest.TestCase):

    def setUp(self):
        self.videos = client.VideoSearch()

    def test_short_videos_tab(self):
        url = self.videos.build_search_url('jensen huang', duration='short', time_filter='past-7-days', short=True)
        self.assertEqual(url, 'https://www.google.com/search?q=jensen%20huang&udm=short_vids&tbs=dur:s,qdr:w')

    def test_cards_from_short_videos_tab(self):
        # card lines as read from the live Short videos tab
        rows = [{'url': 'https://www.youtube.com/shorts/TLTNkrfD-SM', 'publisher': 'YouTube', 'google_link': '',
                 'lines': ['0:51', "Jensen Huang is back as Nvidia's CEO", 'YouTube \u00b7 The Verge']},
                {'url': '', 'google_link': 'https://www.google.com/goto?url=ig',
                 'lines': ['1:00', "Jensen Huang's return to Nvidia sends a terrible message ...", 'Instagram \u00b7 Scott Galloway']},
                {'url': '', 'google_link': 'https://www.google.com/goto?url=nyt',
                 'lines': ['1:07', 'Nvidia Reinstates Jensen Huang Following Affair Revelations', 'The New York Times']}]
        results = self.videos.parse_short_results(rows)
        self.assertEqual(results[0], {'title': "Jensen Huang is back as Nvidia's CEO",
                                      'url': 'https://www.youtube.com/shorts/TLTNkrfD-SM', 'site': 'YouTube',
                                      'channel': 'The Verge', 'duration': '0:51', 'google_link': '', 'picture': ''})
        self.assertEqual((results[1]['site'], results[1]['channel'], results[1]['url']),
                         ('Instagram', 'Scott Galloway', 'https://www.google.com/goto?url=ig'))
        # a video on the publisher's own site has no "platform · channel" line
        self.assertEqual((results[2]['site'], results[2]['channel'], results[2]['title']),
                         ('The New York Times', '', 'Nvidia Reinstates Jensen Huang Following Affair Revelations'))

    def results(self):
        return [{'url': 'https://www.youtube.com/shorts/a', 'google_link': ''},
                {'url': 'https://www.google.com/goto?url=ig', 'google_link': 'https://www.google.com/goto?url=ig'},
                {'url': 'https://www.google.com/goto?url=fb', 'google_link': 'https://www.google.com/goto?url=fb'}]

    def test_google_links_are_resolved(self):
        results = self.results()
        redirects = {'https://www.google.com/goto?url=ig': 'https://www.instagram.com/reel/x/'}
        arguments = {'proxy': None, 'silent_mode': True, 'links_only': False}
        with mock.patch.object(google_links, 'resolve_link', side_effect=lambda l, p: redirects.get(l, l)) as http, \
                mock.patch.object(google_links, 'resolve_in_browser',
                                  return_value='https://www.facebook.com/reel/y') as browser_resolve, \
                mock.patch.object(google_links.time, 'time', return_value=0):
            self.videos.resolve_short_links(results, arguments, mock.Mock())
        self.assertEqual([r['url'] for r in results], ['https://www.youtube.com/shorts/a',
                                                       'https://www.instagram.com/reel/x/',
                                                       'https://www.facebook.com/reel/y'])
        self.assertEqual(http.call_count, 2)  # the YouTube address was already known
        browser_resolve.assert_called_once()  # only the link Google did not resolve directly

    def test_downloading_waits_out_google_but_link_lists_do_not(self):
        for links_only, expected in ((False, 300), (True, 20)):
            with mock.patch.object(google_links, 'resolve_link', side_effect=lambda l, p: l), \
                    mock.patch.object(google_links, 'resolve_all_in_browser') as resolve_all:
                self.videos.resolve_short_links(self.results(), {'proxy': None, 'silent_mode': True,
                                                                 'links_only': links_only}, mock.Mock())
            self.assertEqual(resolve_all.call_args[1]['slow_after'], expected)


class TestVideoFormatAndName(unittest.TestCase):

    def options_for(self, title, max_height=360):
        fake_yt_dlp = mock.MagicMock()
        ydl = fake_yt_dlp.YoutubeDL.return_value.__enter__.return_value
        ydl.extract_info.return_value = {'requested_downloads': [{'filepath': '/v/1.x.mp4'}]}
        with mock.patch.dict('sys.modules', {'yt_dlp': fake_yt_dlp}):
            client.VideoSearch().download_video('https://youtu.be/x', 'out', 2, max_height, None, title)
        return fake_yt_dlp.YoutubeDL.call_args[0][0]

    def test_resolution_is_measured_on_the_shorter_side(self):
        # "360p" is 640x360 for a normal video and 360x640 for a vertical short
        self.assertEqual(self.options_for('x')['format_sort'], ['res:360'])

    def test_file_named_after_google_title(self):
        outtmpl = self.options_for('Nvidia: 100% "back" / again')['outtmpl']
        self.assertEqual(outtmpl, os.path.join('out', '2.Nvidia_ 100%% _back_ _ again [%(id)s].%(ext)s'))

    def test_without_title_the_site_title_is_used(self):
        self.assertEqual(self.options_for(None)['outtmpl'], os.path.join('out', '2.%(title).80B [%(id)s].%(ext)s'))


if __name__ == '__main__':
    unittest.main()
