"""Image downloads: proxies, retries, temporary files, reruns, names."""

import os
import shutil
import socket
import sys
import tempfile
import time
import unittest
from unittest import mock

from http.client import IncompleteRead

try:
    from urllib.error import HTTPError, URLError
except ImportError:  # Python 2
    from urllib2 import HTTPError, URLError

from cuttings.search.images import cli, client, files as images_files
from cuttings.search.videos import client as videos_client


class FakeResponse(object):
    def __init__(self, data=b'fake image bytes', content_type='image/jpeg', headers=None, fail_after=None):
        self.data = data
        self.headers = {'Content-Type': content_type}
        self.headers.update(headers or {})
        self.fail_after = fail_after  # raise while reading, like a dropped connection

    def read(self, size=-1):
        if self.fail_after is not None:
            raise IncompleteRead(b'partial')
        if size is None or size < 0:
            size = len(self.data)
        chunk, self.data = self.data[:size], self.data[size:]
        return chunk

    def close(self):
        pass


def http_error(code, headers=None):
    return HTTPError('https://example.com/a.jpg', code, 'error %d' % code, headers or {}, None)


def arguments(**overrides):
    values = dict((name, None) for name in cli.args_list)
    values.update(overrides)
    return values


def results_page(count):
    return ''.join('["https://example.com/photos/img%d.jpg"' % i for i in range(1, count + 1))


class TempFolderTest(unittest.TestCase):

    def setUp(self):
        self.response = client.ImageSearch()
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp)
        self.folder = os.path.join(self.tmp, 'cats')
        os.makedirs(self.folder)
        patcher = mock.patch.object(time, 'sleep')
        self.sleep = patcher.start()
        self.addCleanup(patcher.stop)

    def files(self):
        return sorted(name for name in os.listdir(self.folder) if not name.startswith('.'))


# ---------- 1. proxy ----------
class TestProxy(unittest.TestCase):

    def start_browser_options(self, proxy):
        with mock.patch('selenium.webdriver.Chrome') as chrome, \
                mock.patch('webdriver_manager.chrome.ChromeDriverManager') as manager:
            manager.return_value.install.return_value = '/fake/chromedriver'
            client.ImageSearch().start_browser(None, False, None, proxy)
        return chrome.call_args[1]['options'].arguments

    def test_proxy_is_passed_to_chrome(self):
        self.assertIn('--proxy-server=127.0.0.1:8080', self.start_browser_options('127.0.0.1:8080'))

    def test_no_proxy_by_default(self):
        self.assertFalse([a for a in self.start_browser_options(None) if a.startswith('--proxy-server')])

    def test_image_downloads_use_the_proxy_without_environment_variables(self):
        response = client.ImageSearch()
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp)
        with mock.patch.dict(os.environ, {}, clear=False), \
                mock.patch.object(response, 'start_browser', return_value=mock.Mock()), \
                mock.patch.object(response, 'download_extended_page', return_value=''):
            os.environ.pop('http_proxy', None)
            response.download_executor(arguments(keywords='cats', limit=1, silent_mode=True,
                                                 output_directory=tmp, proxy='127.0.0.1:8080'))
            self.assertNotIn('http_proxy', os.environ)
        opener = mock.Mock()
        opener.open.return_value = FakeResponse()
        with mock.patch.object(images_files, 'build_opener', return_value=opener) as build_opener, \
                mock.patch.object(images_files, 'ProxyHandler') as proxy_handler:
            status = response.fetch_to_file('https://example.com/a.jpg', tmp)[0]
        self.assertEqual(status, 'success')
        proxy_handler.assert_called_once_with({'http': 'http://127.0.0.1:8080', 'https': 'http://127.0.0.1:8080'})
        opener.open.assert_called_once()

    def test_proxy_is_passed_to_yt_dlp(self):
        fake_yt_dlp = mock.MagicMock()
        ydl = fake_yt_dlp.YoutubeDL.return_value.__enter__.return_value
        ydl.extract_info.return_value = {'requested_downloads': [{'filepath': '/v/1.x.mp4'}]}
        with mock.patch.dict(sys.modules, {'yt_dlp': fake_yt_dlp}):
            videos_client.VideoSearch().download_video('https://youtu.be/x', '.', 1, 360, '127.0.0.1:8080')
        self.assertEqual(fake_yt_dlp.YoutubeDL.call_args[0][0]['proxy'], 'http://127.0.0.1:8080')


# ---------- 2. retries ----------
class TestRetries(TempFolderTest):

    def fetch(self):
        return self.response.fetch_to_file('https://example.com/a.jpg', self.folder)

    def test_429_is_retried_after_retry_after(self):
        responses = [http_error(429, {'Retry-After': '3'}), FakeResponse()]
        with mock.patch.object(images_files, 'urlopen', side_effect=responses):
            status, message, temp_path = self.fetch()
        self.assertEqual(status, 'success')
        self.sleep.assert_called_once_with(3.0)

    def test_server_errors_are_retried_with_growing_waits(self):
        with mock.patch.object(images_files, 'urlopen', side_effect=[http_error(503)] * 4) as urlopen:
            status, message, temp_path = self.fetch()
        self.assertEqual(status, 'fail')
        self.assertEqual(urlopen.call_count, 4)  # first try + 3 retries
        self.assertEqual([c[0][0] for c in self.sleep.call_args_list], [1, 2, 4])

    def test_404_is_not_retried(self):
        with mock.patch.object(images_files, 'urlopen', side_effect=[http_error(404)]) as urlopen:
            status, message, temp_path = self.fetch()
        self.assertEqual(status, 'fail')
        self.assertEqual(urlopen.call_count, 1)

    def test_timeout_is_retried(self):
        responses = [URLError(socket.timeout('timed out')), FakeResponse()]
        with mock.patch.object(images_files, 'urlopen', side_effect=responses):
            self.assertEqual(self.fetch()[0], 'success')

    def test_long_retry_after_is_capped(self):
        responses = [http_error(429, {'Retry-After': '3600'}), FakeResponse()]
        with mock.patch.object(images_files, 'urlopen', side_effect=responses):
            self.fetch()
        self.sleep.assert_called_once_with(60)


# ---------- 3. temporary files and size limit ----------
class TestTemporaryFiles(TempFolderTest):

    def download(self, response, max_size=None):
        with mock.patch.object(images_files, 'urlopen', return_value=response):
            return self.response.download_image(
                'https://example.com/photo.jpg', 'jpg', self.tmp, 'cats', 1, False, None, None, False,
                False, False, None, '', True, False, None, None, None, max_size)

    def test_dropped_connection_leaves_no_file(self):
        status = self.download(FakeResponse(fail_after=0))[0]
        self.assertEqual(status, 'fail')
        self.assertEqual(os.listdir(self.folder), [])

    def test_success_leaves_only_the_final_file(self):
        self.assertEqual(self.download(FakeResponse())[0], 'success')
        self.assertEqual(os.listdir(self.folder), ['1.photo.jpg'])

    def test_max_size_from_content_length(self):
        status, message, name, path = self.download(FakeResponse(headers={'Content-Length': '5000'}), max_size=1000)
        self.assertEqual(status, 'fail')
        self.assertIn('max_size', message)
        self.assertEqual(os.listdir(self.folder), [])

    def test_max_size_while_reading(self):
        # no Content-Length header: the limit is enforced while the data arrives
        status, message, name, path = self.download(FakeResponse(data=b'x' * 5000), max_size=1000)
        self.assertEqual(status, 'fail')
        self.assertEqual(os.listdir(self.folder), [])


# ---------- 4. reruns ----------
class TestReruns(TempFolderTest):

    def run_page(self, count, limit, **extra):
        with mock.patch.object(images_files, 'urlopen', side_effect=lambda *a, **k: FakeResponse()):
            return self.response._get_all_items(results_page(count), self.tmp, 'cats', limit,
                                                 arguments(silent_mode=True, **extra))

    def test_rerun_skips_downloaded_images_and_continues_numbering(self):
        self.run_page(6, 3)
        self.assertEqual(self.files(), ['1.img1.jpg', '2.img2.jpg', '3.img3.jpg'])
        self.run_page(6, 3)
        self.assertEqual(self.files(), ['1.img1.jpg', '2.img2.jpg', '3.img3.jpg',
                                        '4.img4.jpg', '5.img5.jpg', '6.img6.jpg'])

    def test_redownload_downloads_again_without_overwriting(self):
        self.run_page(3, 3)
        self.run_page(3, 3, redownload=True)
        self.assertEqual(len(self.files()), 6)

    def test_numbering_continues_after_files_without_a_record(self):
        for name in ['1.old.jpg', '7.old.jpg', 'notes.txt']:
            open(os.path.join(self.folder, name), 'w').close()
        self.run_page(1, 1)
        self.assertIn('8.img1.jpg', self.files())


# ---------- 5. file names ----------
class TestCleanImageName(unittest.TestCase):

    def setUp(self):
        self.response = client.ImageSearch()

    def test_url_encoding_is_decoded(self):
        self.assertEqual(self.response.clean_image_name('https://x.org/Red_Panda_%2824986761703%29.jpg', 'jpg'),
                         'Red_Panda_(24986761703).jpg')

    def test_query_string_is_removed(self):
        self.assertEqual(self.response.clean_image_name('https://x.org/a/photo?id=5&w=100', 'png'), 'photo.png')

    def test_illegal_characters_are_replaced(self):
        self.assertEqual(self.response.clean_image_name('https://x.org/a%3Ab%7Cc.jpg', 'jpg'), 'a_b_c.jpg')

    def test_long_names_are_shortened(self):
        name = self.response.clean_image_name('https://x.org/' + 'n' * 400 + '.jpg', 'jpg')
        self.assertLessEqual(len(name.encode('utf-8')), 150)
        self.assertTrue(name.endswith('.jpg'))

    def test_long_non_ascii_names_fit_in_bytes(self):
        name = self.response.clean_image_name('https://x.org/' + '%E7%8C%AB' * 200 + '.jpg', 'jpg')
        self.assertLessEqual(len(name.encode('utf-8')), 150)

    def test_empty_name(self):
        self.assertEqual(self.response.clean_image_name('https://x.org/', 'jpg'), 'image.jpg')
