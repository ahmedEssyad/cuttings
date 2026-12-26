"""The server: tool registration, pictures, CAPTCHAs, plain errors."""

import asyncio
import io
import os
import shutil
import tempfile
import unittest
from unittest import mock

import pytest

from PIL import Image as PILImage

from mcp.server.mcpserver.exceptions import ToolError

import socket

pytest.importorskip('mcp')
pytest.importorskip('PIL')

from cuttings.mcp_server import app, browsing, config, failures, imaging, safety, state  # noqa: E402
from cuttings.mcp_server.tools import search as tools_search  # noqa: E402
from cuttings.search.news import client  # noqa: E402
from tests import support  # noqa: E402


class TestServer(unittest.TestCase):

    def test_tools(self):
        tools = asyncio.run(app.server.list_tools())
        self.assertEqual(sorted(t.name for t in tools),
                         ['account_posts', 'brand_palette', 'browser', 'cancel_job', 'capture_quote', 'check_assets', 'check_script', 'claims',
                          'coverage', 'credits', 'cross_check', 'cut_clip', 'data_pack',
                          'do_not_show', 'download', 'fact_sheet', 'find_moment', 'find_people_footage', 'find_stories',
                          'forget', 'get_logo', 'harvest_moments', 'headline_card', 'health_check',
                          'how_others_told_it', 'job_status', 'more_like_this', 'notes', 'official_media',
                          'profile', 'reaction_footage', 'read_article',
                          'refresh_manifest', 'results', 'screenshot', 'search_by_picture', 'search_commons',
                          'search_history', 'search_images', 'search_news', 'search_posts', 'search_videos', 'session_status', 'set_project', 'sign_in', 'sign_out', 'source_pack',
                          'stock_series', 'story', 'storyboard', 'tag_asset', 'timeline', 'transcribe', 'video_details', 'video_frames',
                          'view',
                          'visual_ideas'])
        # every tool explains itself to Claude
        self.assertTrue(all(len(t.description or '') > 40 for t in tools))


class TestPictures(unittest.TestCase):

    def test_contact_sheet_grid_and_size(self):
        tiles = [('img-%d' % i, PILImage.new('RGB', (1600, 900), 'blue')) for i in range(1, 10)]
        data = imaging.contact_sheet(tiles)
        picture = PILImage.open(io.BytesIO(data))
        self.assertEqual(picture.format, 'JPEG')
        # 9 pictures: 4 columns, 3 rows; about 1120x700, so about 1000 tokens to look at
        self.assertEqual(picture.size, (4 * config.TILE_WIDTH, 3 * (config.TILE_HEIGHT + 22)))

    def test_long_page_in_parts(self):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp)
        path = support.png_file(os.path.join(tmp, 'page.png'), 1280, 4000)
        data, part, total = imaging.parts(path, 3)
        self.assertEqual((part, total), (3, 3))
        picture = PILImage.open(io.BytesIO(data))
        # last part: 4000 - 2 * 1600 = 800 px high, shown 1000 wide
        self.assertEqual(picture.size, (1000, 625))
        self.assertEqual(imaging.parts(path, 99)[1], 3)  # past the end -> last part

    def test_image_file_names(self):
        images = state.session.images
        record = {'url': 'https://x.org/photos/rtx-5090-board.jpg', 'format': 'jpg', 'query': 'nvidia gpu'}
        self.assertEqual(imaging.image_file_name(images, record), 'rtx-5090-board.jpg')
        token = {'url': 'https://lh3.example.com/q345-mAstem2mgG91ydbtM4LJ9HiTW726o60-QPxKgX5U4G76jSua9YgRi.jpeg',
                 'format': 'jpeg', 'query': 'nvidia gpu chip'}
        self.assertEqual(imaging.image_file_name(images, token), 'nvidia gpu chip.jpeg')
        self.assertEqual(safety.host_of('https://www.nvidia.com/a/b.jpg'), 'nvidia.com')


class TestCaptcha(support.SessionTest):

    def test_visible_browser_asks_the_user(self):
        self.session.browser_visible = True
        self.addCleanup(setattr, self.session, 'browser_visible', False)
        self.assertIn('ask the user to do it there', str(self.session.captcha_error()))

    def test_search_that_hit_a_captcha_says_so(self):
        browser = mock.Mock(page_source='<form id="captcha-form">', current_url='https://www.google.com/sorry/index')
        self.session.browser = browser
        with mock.patch.object(self.session, 'get_browser', return_value=browser), \
                mock.patch.object(client.NewsSearch, 'search', return_value=[]):
            with self.assertRaises(ToolError) as raised:
                tools_search.search_news('nvidia')
        self.assertIn('CAPTCHA', str(raised.exception))

    def test_search_with_no_results_is_not_an_error(self):
        browser = mock.Mock(page_source='<html>no results</html>', current_url='https://www.google.com/search?q=x')
        self.session.browser = browser
        with mock.patch.object(self.session, 'get_browser', return_value=browser), \
                mock.patch.object(client.NewsSearch, 'search', return_value=[]):
            self.assertIn('No news found', tools_search.search_news('zzqx'))


class TestPlainErrors(unittest.TestCase):

    def test_messages(self):
        alert = type('UnexpectedAlertPresentException', (Exception,), {})('Alert Text: Error fetching quote:8\nMessage: unexpected alert open')
        self.assertEqual(failures.plain_error(alert), 'the page showed a pop-up message ("Error fetching quote:8")')
        timeout = type('TimeoutException', (Exception,), {})('Message: timeout: Timed out receiving message')
        self.assertEqual(failures.plain_error(timeout), 'the page took too long to load')
        other = Exception('Message: unknown error: net::ERR_NAME_NOT_RESOLVED\n  (Session info: chrome=158)\nStacktrace: ...')
        self.assertEqual(failures.plain_error(other), 'unknown error: net::ERR_NAME_NOT_RESOLVED')

    def test_alert_is_dismissed_and_the_page_tried_again(self):
        alert = type('UnexpectedAlertPresentException', (Exception,), {})('Alert Text: Error fetching quote:8')
        browser = mock.Mock(current_url='https://www.cnbc.com/one')
        session = state.session
        with mock.patch.object(session, 'get_browser', return_value=browser), \
                mock.patch.object(session, 'browser', browser), \
                mock.patch.object(client.NewsSearch, 'open_article', side_effect=[alert, 'ok']), \
                mock.patch.object(session, 'check_landing', return_value='https://www.cnbc.com/one'), \
                mock.patch.object(socket, 'getaddrinfo', return_value=[(None, None, None, None, ('93.184.216.34', 0))]):
            self.assertEqual(browsing.open_page('https://www.cnbc.com/one'), 'https://www.cnbc.com/one')
        browser.switch_to.alert.dismiss.assert_called_once_with()
