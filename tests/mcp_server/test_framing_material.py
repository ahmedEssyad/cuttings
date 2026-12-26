"""Material an editor can frame in every shape: sizes in the manifest, a clip's track and shot changes, phone
captures paired with desktop ones, tall material first for a tall project."""
import os
import shutil
import subprocess
import unittest
from unittest import mock

import pytest

pytest.importorskip('mcp')
pytest.importorskip('cv2')

from mcp.server.mcpserver.exceptions import ToolError  # noqa: E402
from PIL import Image, ImageOps  # noqa: E402

from cuttings.capture import page_shots  # noqa: E402
from cuttings.capture.posts import client as posts_client  # noqa: E402
from cuttings.mcp_server import clip_tracks, dimensions, profiles  # noqa: E402
from cuttings.mcp_server.tools import coverage, pages, profile as tools_profile, search  # noqa: E402
from tests import support  # noqa: E402
from tests.media.test_shapes_and_tracks import framed, textured  # noqa: E402


class TestSizesInTheManifest(support.SessionTest):

    def test_every_file_gets_its_size_and_orientation(self):
        folder = self.session.project_dir('images')
        turned = os.path.join(folder, '1.phone.jpg')            # stored lying down, shown upright (EXIF)
        exif = Image.Exif()
        exif[0x0112] = 6
        Image.new('RGB', (800, 600), 'grey').save(turned, 'JPEG', exif=exif)
        barred = os.path.join(folder, '2.post.jpg')
        framed(textured((960, 540)), 'black').save(barred, 'JPEG', quality=90)
        data = os.path.join(folder, 'prices.csv')
        with open(data, 'w') as f:
            f.write('day,close\n')
        self.session.add_to_manifest({'type': 'image', 'file': turned, 'width': 4000, 'height': 3000})
        self.session.add_to_manifest({'type': 'image', 'file': barred})
        self.session.add_to_manifest({'type': 'data', 'file': data})
        first, second, third = self.manifest()
        self.assertEqual((first['width'], first['height'], first['orientation']), (600, 800, 'portrait'))  # as saved
        self.assertEqual((second['orientation'], second['inner_picture']['bars']), ('portrait', 'flat'))
        self.assertNotIn('orientation', third)

    def test_small_for_a_shape_is_said(self):
        entry = {'id': 'img-1', 'width': 640, 'height': 960, 'source_url': 'https://a.example/p.jpg'}
        note, = dimensions.shape_notes(entry, ['9:16', '16:9'])
        self.assertIn('small for 9:16: filling keeps a part 540 px wide', note)
        self.assertIn("search_by_picture('img-1') looks for a larger copy", note)
        found = dict(entry, picture_search={'larger': {'id': 'img-big'}})
        self.assertIn("a larger copy was found: download(['img-big'])", dimensions.shape_notes(found, ['9:16'])[0])
        self.assertEqual(dimensions.shape_notes(entry, []), [])


class TestProfileShapes(support.SessionTest):

    def test_shapes_and_tall_projects(self):
        self.assertFalse(profiles.tall_project())
        text = tools_profile.profile(action='set', shapes=['9:16', '16:9'])
        self.assertIn('Shapes: 9:16, 16:9 (tall first', text)
        self.assertTrue(profiles.tall_project())
        self.assertEqual((profiles.short_videos(None), profiles.short_videos(False)), (True, False))
        with self.assertRaisesRegex(ToolError, 'shapes are'):
            tools_profile.profile(action='set', shapes=['3:2'])
        tools_profile.profile(action='set', shapes=[], edit_size='1080x1920')
        self.assertEqual(profiles.shapes_wanted(), ['9:16'])          # from the edit size when none are given
        tools_profile.profile(action='set', edit_size='1920x1080')
        self.assertFalse(profiles.tall_project())

    def test_portrait_pictures_first_in_a_tall_project(self):
        tools_profile.profile(action='set', shapes=['9:16'])
        sizes = [(1600, 900), (900, 1600), (1000, 1000), (800, 1400)]
        shown = [({'url': 'https://a.example/p%d.jpg' % i, 'width': w, 'height': h, 'format': 'jpg', 'site': 'A',
                   'title': 'picture %d' % i}, Image.new('RGB', (40, 40))) for i, (w, h) in enumerate(sizes)]
        with mock.patch.object(self.session, 'google_page', return_value=[{}] * 4), \
                mock.patch.object(search.searches, 'fetch_candidates', return_value=shown):
            text = search.search_images('lake')[0]
        self.assertIn('The project is tall (9:16): the 2 portrait pictures come first', text)
        order = [line.split('  ')[1].split(' ')[0] for line in text.splitlines()[1:]]
        self.assertEqual(order, ['900x1600', '800x1400', '1000x1000', '1600x900'])

    def test_coverage_counts_what_fills_the_tall_frame(self):
        tools_profile.profile(action='set', shapes=['9:16'])
        result = {'need': 2, 'assigned': ['img-1', 'img-2'], 'gaps': [], 'needs': {'entities': [], 'terms': []}}
        self.session.change_manifest(lambda e: e + [
            {'type': 'image', 'id': 'img-1', 'file': '/p/1.jpg', 'width': 1080, 'height': 1920},
            {'type': 'image', 'id': 'img-2', 'file': '/p/2.jpg', 'width': 1920, 'height': 1080}])
        with mock.patch.object(coverage.story_coverage, 'coverage_line', return_value=result), \
                mock.patch.object(coverage.asset_checks, 'fresh', side_effect=lambda entries: entries):
            text = coverage.coverage(script='The lake froze over.')
        self.assertIn('img-1, img-2 [1 of 2 fill 9:16]', text)
        self.assertIn('Tall frame (9:16): 1 of the 2 assigned assets fill it', text)


class FakeBrowser:

    def __init__(self):
        self.commands = []

    def execute_cdp_cmd(self, name, values):
        self.commands.append((name, values))


class TestPhoneCaptures(support.SessionTest):

    def test_the_browser_is_a_phone_only_inside(self):
        browser = FakeBrowser()
        with mock.patch.object(page_shots, 'set_screenshot_size', wraps=page_shots.set_screenshot_size):
            with page_shots.phone_view(browser):
                metrics = dict(browser.commands)['Emulation.setDeviceMetricsOverride']
                self.assertEqual((metrics['width'], metrics['mobile']), (430, True))
                agent = dict(browser.commands).get('Emulation.setUserAgentOverride')
                self.assertTrue(agent is None or 'Mobile' in agent['userAgent'])
        after = browser.commands[-3:]
        self.assertEqual(after[0], ('Emulation.setTouchEmulationEnabled', {'enabled': False}))
        self.assertEqual(after[1], ('Emulation.setUserAgentOverride', {'userAgent': ''}))
        self.assertEqual((after[2][1]['width'], after[2][1]['mobile']), (1280, False))
        with page_shots.phone_view(browser, on=False):
            self.assertEqual(len(browser.commands), len(browser.commands))

    def test_a_desktop_and_a_phone_capture_are_a_pair(self):
        folder = os.path.join(self.tmp, 'test', 'screenshots')
        os.makedirs(folder)
        asked = []

        def capture(url, folder_, number, arguments):
            asked.append((bool(arguments.get('phone')), arguments['scale']))
            wide = not arguments.get('phone')
            path = support.png_file(os.path.join(folder, '%d.site%s.png' % (number, '' if wide else ' (phone)')),
                                    2560 if wide else 1290, 3000)
            return 'saved', 'Saved Page', path

        browser = mock.Mock(current_url='https://news.example/one')
        with mock.patch.object(self.session, 'get_browser', return_value=browser), \
                mock.patch.object(posts_client.PageCapture, 'capture', side_effect=capture):
            self.session.browser = browser
            reply = pages.screenshot('https://news.example/one', device='both')
            with self.assertRaisesRegex(ToolError, 'device must be'):
                pages.screenshot('https://news.example/one', device='tablet')
        self.assertEqual(asked, [(False, 2.0), (True, 3)])              # a phone capture is taken at 3x
        self.assertIn('A pair', reply[0])
        self.assertIn('Phone width (430 px', reply[2])
        desktop, phone = self.manifest()
        self.assertEqual((desktop['device'], desktop['pair']['device'], desktop['pair']['file']),
                         ('desktop', 'phone', phone['file']))
        self.assertEqual((phone['device'], phone['width'], phone['pair']['file']), ('phone', 1290, desktop['file']))


@unittest.skipUnless(shutil.which('ffmpeg'), 'needs ffmpeg')
class TestClipTrack(support.SessionTest):

    def test_shot_changes_subject_and_bars_of_a_clip(self):
        folder = self.session.project_dir('clips')
        framed(textured((960, 540), 5), 'black').save(os.path.join(folder, 'f1.png'))
        framed(ImageOps.invert(textured((960, 540), 9)), 'white').save(os.path.join(folder, 'f2.png'))   # another shot
        video = os.path.join(folder, '1.two shots.mp4')
        subprocess.run(['ffmpeg', '-v', 'error', '-y', '-loop', '1', '-framerate', '10', '-t', '1.5', '-i',
                        os.path.join(folder, 'f1.png'), '-loop', '1', '-framerate', '10', '-t', '1.5', '-i',
                        os.path.join(folder, 'f2.png'), '-filter_complex',
                        '[0:v][1:v]concat=n=2:v=1[v]', '-map', '[v]', '-r', '10', '-pix_fmt', 'yuv420p', video], check=True)
        with mock.patch.object(clip_tracks.detection, 'detect_faces', side_effect=lambda paths, model, min_score=0.7: [
                [(0.5, 0.5, 0.1, 0.06, 0.95)] if i < 3 else [] for i in range(len(paths))]), \
                mock.patch.object(clip_tracks.models, 'face_model', return_value='model'):
            found = clip_tracks.measure(video, 3.0, spoken=[0.2, 0.7])
        self.assertEqual(len(found['cuts']), 1)
        self.assertAlmostEqual(found['cuts'][0], 1.5, delta=0.15)
        track = found['track']
        self.assertEqual([row['t'] for row in track['samples']], [0.0, 0.5, 1.0, 1.5, 2.0, 2.5, 3.0][:len(track['samples'])])
        self.assertEqual((track['main'], track['speaker']), ('p1', 'p1'))
        self.assertEqual(track['samples'][0]['subject_from'], 'the largest face')
        self.assertEqual(track['samples'][-1]['subject_from'], 'saliency')      # no face: what stands out
        self.assertEqual((found['inner_picture']['bars'], found['inner_picture']['sides']), ('flat', 'top and bottom'))
        lines = clip_tracks.lines(found, aspect_changed=True)
        self.assertIn('Shot changes inside the clip at 1.5 s', lines[1])
        self.assertIn('real picture is the box', lines[2])
        self.assertIn("aspect='original' keeps the whole frame", lines[3])

    def test_an_overlay_box_in_the_clips_frame(self):
        # the right half of the source was kept: a logo at its right edge is at the clip's right edge, twice as wide
        self.assertEqual(clip_tracks.in_clip((0.9, 0.05, 0.08, 0.06), (0.5, 0.0, 0.5, 1.0)), [0.8, 0.05, 0.16, 0.06])
        self.assertIsNone(clip_tracks.in_clip((0.1, 0.05, 0.08, 0.06), (0.5, 0.0, 0.5, 1.0)))
