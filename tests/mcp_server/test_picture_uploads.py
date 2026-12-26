"""search_by_picture(upload=True): a picture with no public address is sent to Google only when asked for,
one picture a call, as a small copy without metadata; a video's frame the same way. Google is faked."""
import os
import unittest
from unittest import mock

import pytest

pytest.importorskip('mcp')
pytest.importorskip('cv2')

from mcp.server.mcpserver.exceptions import ToolError  # noqa: E402
from PIL import Image  # noqa: E402

from cuttings.mcp_server import picture_queries, picture_uploads, state  # noqa: E402
from cuttings.mcp_server.tools import picture_search  # noqa: E402
from cuttings.search.pictures import lens  # noqa: E402
from tests.mcp_server.test_picture_search import data_address  # noqa: E402
from tests.research.test_picture_match import scene  # noqa: E402
from tests.support import SessionTest  # noqa: E402


class TestUploadedSearch(SessionTest):

    def setUp(self):
        super().setUp()
        folder = self.session.project_dir('images')
        self.ours = scene(3, size=(2400, 1600))
        self.path = os.path.join(folder, '1.screen.jpg')
        exif = Image.Exif()
        exif[0x010F] = 'Some Camera'
        self.ours.save(self.path, 'JPEG', quality=90, exif=exif)
        self.video = os.path.join(folder, '2.talk.mp4')
        with open(self.video, 'wb') as f:
            f.write(b'not really a video')
        self.session.change_manifest(lambda e: e + [
            {'type': 'image', 'id': 'img-1', 'file': self.path, 'source_url': None, 'sha256': 'abc'},
            {'type': 'video', 'id': 'vid-1', 'file': self.video, 'source_url': 'https://video.example/talk'}])
        self.sent = []

    def cards(self, picture, tool='search_by_picture', upload=False):
        with Image.open(picture) as copy:
            self.sent.append((picture, upload, copy.size, dict(copy.getexif())))
        return [{'link': 'https://www.google.com/goto?url=1', 'title': 'The talk', 'site': 'Agence Photo',
                 'date': '2021-03-04', 'width': 2400, 'height': 1600,
                 'thumbnail': data_address(self.ours.resize((300, 200)))}]

    def run_tool(self, item, **kwargs):
        with mock.patch.object(picture_queries, 'lens_cards', side_effect=self.cards), \
                mock.patch.object(picture_queries.links, 'google_link',
                                  side_effect=lambda link, tool=None: ('https://agency.example/talk', '')), \
                mock.patch.object(picture_queries, 'archived', return_value=(None, None)):
            return picture_search.search_by_picture(item, **kwargs)

    def test_nothing_is_sent_unless_asked(self):
        for item, kwargs in (('img-1', {}), ('vid-1', {}), ('vid-1', {'at': 3.0})):
            with self.assertRaisesRegex(ToolError, 'Ask the user about THIS picture'):
                self.run_tool(item, **kwargs)
        with self.assertRaisesRegex(ToolError, 'one picture a call'):
            self.run_tool(['img-1'], upload=True)
        with self.assertRaisesRegex(ToolError, 'one picture a call'):
            self.run_tool('all', upload=True)
        self.assertEqual(self.sent, [])

    def test_a_small_copy_without_metadata_is_sent_and_deleted(self):
        text = self.run_tool('img-1', upload=True, story_date='2026-11-20')
        (copy, upload, size, exif), = self.sent
        self.assertEqual((upload, size, exif), (True, (1600, 1067), {}))
        self.assertFalse(os.path.exists(copy))
        self.assertNotEqual(os.path.realpath(copy), os.path.realpath(self.path))
        self.assertIn('img-1: searched with a copy sent to Google', text)
        self.assertIn('1 of 1 results checked are this picture', text)
        self.assertIn('OLDER PICTURE', text)
        record = [e for e in self.manifest() if e['id'] == 'img-1'][0]['picture_search']
        self.assertEqual((record['uploaded'], record['copies']), (True, 1))
        self.assertIsNone(picture_queries.cached('abc'))                 # kept apart from a search by address
        self.assertIsNotNone(picture_queries.cached('abc.upload'))
        self.run_tool('img-1', upload=True)                                # the kept search: nothing sent again
        self.assertEqual(len(self.sent), 1)

    def test_a_frame_of_a_video(self):
        def ffmpeg(tool, arguments, **kwargs):
            self.assertIn('12.500', arguments)
            self.ours.resize((1280, 853)).save(arguments[-1][len('file:'):], 'JPEG')
            return mock.Mock(returncode=0)
        with mock.patch.object(picture_uploads.sandbox, 'run_media', side_effect=ffmpeg):
            with self.assertRaisesRegex(ToolError, 'give at=<seconds>'):
                self.run_tool('vid-1', upload=True)
            text = self.run_tool('vid-1', upload=True, at=12.5)
        self.assertIn('vid-1@12.5s: searched with a copy sent to Google', text)
        self.assertEqual(self.sent[0][2], (1280, 853))
        video = [e for e in self.manifest() if e['id'] == 'vid-1'][0]
        self.assertEqual(video['frame_searches']['12.5']['origin']['kind'], 'agency')
        self.assertEqual((video['picture_search']['frame_at'], video['picture_search']['earliest']['date'],
                          video['picture_search']['origin']), (12.5, '2021-03-04', None))   # not the video's credit

    def test_flagged_pictures_stay_refused(self):
        self.session.change_manifest(lambda e: [dict(x, do_not_show=['Jane Doe']) for x in e])
        with self.assertRaisesRegex(ToolError, 'do-not-show'):
            self.run_tool('img-1', upload=True)
        self.assertEqual(self.sent, [])


class FakeDriver:

    def __init__(self, button=True, field=True, lands=True):
        self.button, self.lands, self.current_url, self.steps = button, lands, lens.UPLOAD_PAGE, []
        self.field = mock.Mock(send_keys=self.send) if field else None

    def execute_script(self, script):
        return self.button

    def find_elements(self, by, selector):
        return [self.field] if self.field else []

    def send(self, path):
        self.steps.append('sent ' + path)
        if self.lands:
            self.current_url = 'https://www.google.com/search?vsrid=abc&udm=26'


class TestLensUpload(unittest.TestCase):

    def test_the_file_goes_after_the_pacing(self):
        driver = FakeDriver()
        self.assertIsNone(lens.upload(driver, '/tmp/a.jpg', before_sending=lambda: driver.steps.append('paced'),
                                      sleep=lambda s: None))
        self.assertEqual(driver.steps, ['paced', 'sent /tmp/a.jpg'])

    def test_a_changed_page_sends_nothing(self):
        for driver in (FakeDriver(button=False), FakeDriver(field=False)):
            self.assertIn('nothing was uploaded', lens.upload(driver, '/tmp/a.jpg', sleep=lambda s: None))
            self.assertEqual(driver.steps, [])
        self.assertIn('no results page', lens.upload(FakeDriver(lands=False), '/tmp/a.jpg', wait=1,
                                                     sleep=lambda s: None))


class TestPagesCounted(unittest.TestCase):

    def test_a_page_the_form_loads_counts_as_a_request(self):
        browser, turn = mock.Mock(), mock.Mock()
        with state.paced(browser, turn):
            browser.get('https://www.google.com/imghp')
            browser.other_google_page()
        turn.next_page.assert_called_once_with()
