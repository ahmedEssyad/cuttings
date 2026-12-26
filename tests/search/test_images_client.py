"""
Tests for fixes made in the cuttings fork:
- filter mapping typos (teal, >1024*768, webp, Hebrew)
- failed file writes are reported as failures
- returned image name matches the file actually written (with --no_numbering)
- 'jpg' and 'jpeg' are treated as the same format
- similar_images builds a URL-encoded reverse image search URL
- download() runs every record of a config file
- Google's CAPTCHA page is detected
"""

import json
import os
import shutil
import tempfile
import unittest
from unittest import mock

from cuttings.search.images import cli, client, files, settings
import time


def base_arguments(**overrides):
    arguments = dict((name, None) for name in cli.args_list)
    arguments.update(overrides)
    return arguments


class FakeResponse(object):
    def __init__(self, data=b'fake image bytes', content_type='image/jpeg', headers=None):
        self.data = data
        self.headers = {'Content-Type': content_type}
        self.headers.update(headers or {})

    def read(self, size=-1):
        # like a real response: returns the data (in chunks), then b''
        if size is None or size < 0:
            size = len(self.data)
        chunk, self.data = self.data[:size], self.data[size:]
        return chunk

    def close(self):
        pass


class TestFilterMappings(unittest.TestCase):

    def setUp(self):
        self.response = client.ImageSearch()

    def test_teal_color(self):
        params = self.response.build_url_parameters(base_arguments(color='teal'))
        self.assertIn('isc:teal', params)

    def test_size_1024x768(self):
        params = self.response.build_url_parameters(base_arguments(size='>1024*768'))
        self.assertIn('isz:lt,islt:xga', params)
        self.assertNotIn('visz', params)

    def test_webp_format(self):
        params = self.response.build_url_parameters(base_arguments(format='webp'))
        self.assertIn('ift:webp', params)

    def test_hebrew_has_no_trailing_space(self):
        params = self.response.build_url_parameters(base_arguments(language='Hebrew'))
        self.assertIn('&lr=lang_iw&tbs=', params)


class TestDownloadImage(unittest.TestCase):

    def setUp(self):
        self.response = client.ImageSearch()
        self.tmp = tempfile.mkdtemp()
        os.makedirs(os.path.join(self.tmp, 'cats'))
        patcher = mock.patch.object(files, 'urlopen', return_value=FakeResponse())
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(shutil.rmtree, self.tmp)

    def download(self, image_url='https://example.com/photo.jpg', image_format='jpg',
                 dir_name='cats', no_numbering=False, format=None):
        return self.response.download_image(
            image_url, image_format, self.tmp, dir_name, 3, False, None, None, False,
            no_numbering, False, None, '', True, False, format, None)

    def test_success_with_numbering(self):
        status, message, name, path = self.download()
        self.assertEqual(status, 'success')
        self.assertEqual(name, '3.photo.jpg')
        self.assertTrue(os.path.isfile(path))

    def test_no_numbering_returns_written_name(self):
        status, message, name, path = self.download(no_numbering=True)
        self.assertEqual(status, 'success')
        self.assertEqual(name, 'photo.jpg')
        self.assertEqual(os.path.basename(path), name)
        self.assertTrue(os.path.isfile(path))

    def test_write_failure_is_reported(self):
        # the sub-directory does not exist, so writing the file fails
        status, message, name, path = self.download(dir_name='missing-dir')
        self.assertEqual(status, 'fail')
        self.assertEqual(name, '')
        self.assertEqual(path, '')

    def test_jpeg_matches_jpg_format_filter(self):
        status, message, name, path = self.download(
            image_url='https://example.com/photo.jpeg', image_format='jpeg', format='jpg')
        self.assertEqual(status, 'success')
        self.assertEqual(name, '3.photo.jpeg')

    def test_other_format_still_rejected(self):
        status, message, name, path = self.download(
            image_url='https://example.com/photo.png', image_format='png', format='jpg')
        self.assertEqual(status, 'fail')

    def test_empty_response_is_not_saved(self):
        with mock.patch.object(files, 'urlopen', return_value=FakeResponse(data=b'', content_type='text/html')):
            status, message, name, path = self.download()
        self.assertEqual(status, 'fail')
        self.assertIn('empty', message)
        self.assertEqual(os.listdir(os.path.join(self.tmp, 'cats')), [])

    def test_html_page_is_not_saved(self):
        with mock.patch.object(files, 'urlopen', return_value=FakeResponse(data=b'<html>login</html>', content_type='text/html; charset=UTF-8')):
            status, message, name, path = self.download()
        self.assertEqual(status, 'fail')
        self.assertIn('text/html', message)
        self.assertEqual(os.listdir(os.path.join(self.tmp, 'cats')), [])

    def test_octet_stream_image_is_still_saved(self):
        with mock.patch.object(files, 'urlopen', return_value=FakeResponse(content_type='application/octet-stream')):
            status, message, name, path = self.download()
        self.assertEqual(status, 'success')

    def test_thumbnail_write_failure_is_reported(self):
        status, message = self.response.download_image_thumbnail(
            'https://example.com/thumb.jpg', self.tmp, 'missing-dir', 'x.jpg',
            False, None, False, False, None, '', None)
        self.assertEqual(status, 'fail')


class TestFormatExtraction(unittest.TestCase):

    def test_uppercase_extension_is_lowercased(self):
        response = client.ImageSearch()
        item, _ = response._get_next_item('["https://example.com/a/PHOTO.JPG"')
        self.assertEqual(item['ity'], 'jpg')


class TestJavaScriptEscapes(unittest.TestCase):

    def test_escaped_link_is_decoded(self):
        # as found on a live results page
        response = client.ImageSearch()
        page = r'["https://www.aljazeera.com/a/photo.jpg?resize=770%2C513&quality=80"'
        item, _ = response._get_next_item(page)
        self.assertEqual(item['ou'], 'https://www.aljazeera.com/a/photo.jpg?resize=770%2C513&quality=80')
        self.assertEqual(item['ity'], 'jpg')

    def test_plain_link_unchanged(self):
        response = client.ImageSearch()
        item, _ = response._get_next_item('["https://example.com/a.png"')
        self.assertEqual(item['ou'], 'https://example.com/a.png')


class TestSimilarImages(unittest.TestCase):

    def test_url_is_encoded_and_has_params(self):
        response = client.ImageSearch()
        url = response.build_search_url('', '&tbs=isz:l', None,
                                        'https://example.com/a b.jpg?x=1&y=2', None, False)
        self.assertTrue(url.startswith('https://www.google.com/searchbyimage?'))
        self.assertIn('image_url=https%3A%2F%2Fexample.com%2Fa%20b.jpg%3Fx%3D1%26y%3D2', url)
        self.assertIn('&tbs=isz:l', url)


class TestConfigFile(unittest.TestCase):

    def test_every_record_is_run(self):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp)
        config_path = os.path.join(tmp, 'config.json')
        with open(config_path, 'w') as f:
            json.dump({'Records': [{'keywords': 'cats', 'limit': 1},
                                   {'keywords': 'dogs', 'limit': 2}]}, f)

        response = client.ImageSearch()
        calls = []

        def fake_executor(arguments):
            calls.append(arguments['keywords'])
            return {arguments['keywords']: []}, 1

        with mock.patch.object(response, 'download_executor', side_effect=fake_executor):
            paths, errors = response.download({'config_file': config_path})

        self.assertEqual(calls, ['cats', 'dogs'])
        self.assertEqual(sorted(paths), ['cats', 'dogs'])
        self.assertEqual(errors, 2)


class TestBlockedPage(unittest.TestCase):

    def test_captcha_page_detected(self):
        response = client.ImageSearch()
        self.assertTrue(response.is_blocked_page('<form id="captcha-form" action="index">'))
        self.assertTrue(response.is_blocked_page('Our systems have detected unusual traffic'))
        self.assertFalse(response.is_blocked_page('<html><body>results</body></html>'))

    def test_sorry_url_detected(self):
        response = client.ImageSearch()
        self.assertTrue(response.is_blocked_page('<html></html>', 'https://www.google.com/sorry/index?continue=x'))

    def test_normal_page_javascript_is_not_a_captcha(self):
        # real results pages contain '/sorry/index' in their scripts
        response = client.ImageSearch()
        source = '<script>if(a.pathname.indexOf("/sorry/index")>-1){}</script>'
        self.assertFalse(response.is_blocked_page(source, 'https://www.google.com/search?q=cats&udm=2'))


class TestUserAgent(unittest.TestCase):

    def setUp(self):
        self.response = client.ImageSearch()
        self.tmp = tempfile.mkdtemp()
        os.makedirs(os.path.join(self.tmp, 'cats'))
        self.addCleanup(shutil.rmtree, self.tmp)

    def sent_user_agent(self, user_agent=None):
        with mock.patch.object(files, 'urlopen', return_value=FakeResponse()) as fake_urlopen:
            self.response.download_image(
                'https://example.com/photo.jpg', 'jpg', self.tmp, 'cats', 1, False, None, None, False,
                False, False, None, '', True, False, None, None, user_agent)
        request = fake_urlopen.call_args[0][0]
        return request.get_header('User-agent')

    def test_default_identifies_the_tool(self):
        user_agent = self.sent_user_agent()
        self.assertEqual(user_agent, settings.DEFAULT_USER_AGENT)
        self.assertTrue(user_agent.startswith('cuttings/'))
        self.assertIn('https://github.com/ahmedEssyad/cuttings', user_agent)

    def test_user_agent_can_be_overridden(self):
        self.assertEqual(self.sent_user_agent('MyBrowser/1.0'), 'MyBrowser/1.0')

    def test_no_old_fake_browser_user_agent_left(self):
        with open(client.__file__) as f:
            self.assertNotIn('Chrome/24', f.read())


class FakeBrowser(object):
    """page_source turns from a CAPTCHA page into results after a few checks."""
    def __init__(self, blocked_checks):
        self.checks = 0
        self.blocked_checks = blocked_checks

    current_url = 'https://www.google.com/search?q=cats'

    @property
    def page_source(self):
        self.checks += 1
        if self.checks <= self.blocked_checks:
            return '<form id="captcha-form">'
        return '<html>results</html>'


class TestWaitForCaptcha(unittest.TestCase):

    def setUp(self):
        self.response = client.ImageSearch()
        patcher = mock.patch.object(time, 'sleep')
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_continues_once_solved(self):
        self.assertTrue(self.response.wait_for_captcha(FakeBrowser(blocked_checks=2), 60))

    def test_gives_up_after_timeout(self):
        browser = FakeBrowser(blocked_checks=10 ** 9)
        with mock.patch.object(time, 'time', side_effect=[0, 1, 2, 61]):
            self.assertFalse(self.response.wait_for_captcha(browser, 60))


if __name__ == '__main__':
    unittest.main()
