"""Crops that keep faces in and text out."""

import os
import shutil
import tempfile
import unittest
from unittest import mock

import pytest

pytest.importorskip('mcp')

from cuttings.media import framing, models, sizes  # noqa: E402


class TestCrops(unittest.TestCase):

    def test_vertical_crop_of_a_landscape_video(self):
        plan = framing.plan_crop(1920, 1080, (9, 16))
        self.assertEqual((plan['w'], plan['h'], plan['x'], plan['y']), (608, 1080, 656, 0))
        right = framing.plan_crop(1920, 1080, (9, 16), 'right')
        self.assertEqual(right['x'], 1920 - 608)

    def test_landscape_crop_of_a_vertical_video(self):
        plan = framing.plan_crop(1080, 1920, (16, 10))
        self.assertEqual((plan['w'], plan['h'], plan['x']), (1080, 674, 0))

    def test_auto_face_follows_the_speaker_and_stays_inside(self):
        speaker_right = [[(0.8, 0.35, 0.1, 0.18, 0.94)]] * 5
        plan = framing.plan_crop(1920, 1080, (9, 16), 'auto-face', speaker_right)
        centre = plan['x'] + plan['w'] / 2
        self.assertAlmostEqual(centre / 1920, 0.8, delta=0.01)
        edge = framing.plan_crop(1920, 1080, (9, 16), 'auto-face', [[(0.99, 0.4, 0.05, 0.1, 0.9)]])
        self.assertEqual(edge['x'] + edge['w'], 1920)  # never outside the picture
        self.assertIn('1 of 1', edge['note'])

    def test_auto_face_main_face_and_no_face(self):
        # a small face in the background and the large speaker: the speaker wins
        frames = [[(0.2, 0.5, 0.03, 0.05, 0.9), (0.7, 0.4, 0.12, 0.2, 0.95)]] * 3
        plan = framing.plan_crop(1920, 1080, (1, 1), 'auto-face', frames)
        self.assertEqual(plan['x'], 804)  # 0.7 x 1920 - 540
        none = framing.plan_crop(1920, 1080, (9, 16), 'auto-face', [[], []])
        self.assertIn('no face', none['note'])
        self.assertEqual(none['x'], 656)

    def test_moving_face_is_reported(self):
        frames = [[(0.2 + 0.1 * i, 0.4, 0.1, 0.2, 0.9)] for i in range(8)]  # walks across the picture
        self.assertIn('moves across', framing.plan_crop(1920, 1080, (9, 16), 'auto-face', frames)['note'])

    def test_a_crowd_does_not_steal_the_subject(self):
        # Jensen big in most frames; a different small face in the crowd in each frame
        frames = [[(0.62, 0.3, 0.12, 0.22, 0.9), (0.1 + 0.07 * i, 0.85, 0.03, 0.05, 0.95)] for i in range(10)]
        plan = framing.plan_crop(1920, 1080, (9, 16), 'auto-face', frames)
        self.assertAlmostEqual((plan['x'] + plan['w'] / 2) / 1920, 0.62, delta=0.01)
        self.assertIn('following the main face (seen in 10 of 10', plan['note'])
        steady = framing.plan_crop(1920, 1080, (9, 16), 'auto-face', frames, subject='steady')
        self.assertAlmostEqual((steady['x'] + steady['w'] / 2) / 1920, 0.62, delta=0.01)
        chosen = framing.plan_crop(1920, 1080, (9, 16), 'auto-face', frames, subject=(0.2, 0.5))
        self.assertAlmostEqual((chosen['x'] + chosen['w'] / 2) / 1920, 0.2, delta=0.01)

    def test_head_room_and_an_honest_warning(self):
        # 16:10 out of a 1080x1080 picture: the face high in the crop, not at its bottom edge
        plan = framing.plan_crop(1080, 1080, (16, 10), 'auto-face', [[(0.5, 0.45, 0.15, 0.2, 0.9)]] * 4)
        face_y = 0.45 * 1080
        self.assertAlmostEqual((face_y - plan['y']) / plan['h'], 0.38, delta=0.03)
        self.assertNotIn('WARNING', plan['note'])
        # a face too big for the crop: said, not "centred"
        big = framing.plan_crop(1920, 1080, (9, 16), 'auto-face', [[(0.5, 0.5, 0.5, 0.6, 0.9)]] * 4)  # wider than the crop
        self.assertIn('WARNING: the face does not fit in the crop', big['note'])

    def test_region_inside_a_template(self):
        plan = framing.plan_crop(1280, 720, None, 'auto-content', region=(400, 240, 480, 270))
        self.assertEqual((plan['x'], plan['y'], plan['w'], plan['h']), (400, 240, 480, 270))
        self.assertIn('the moving picture inside the template', plan['note'])

    def test_content_box_and_size_warning(self):
        import numpy
        rng = numpy.random.default_rng(1)
        frames = []
        for _ in range(8):
            frame = numpy.full((180, 320), 240, numpy.uint8)                   # white template, static
            frame[60:150, 100:260] = rng.integers(0, 255, (90, 160), numpy.uint8)  # the inner video moves
            frames.append(frame)
        self.assertEqual(framing.content_box(frames, 1280, 720), (400, 240, 640, 360))
        self.assertIsNone(framing.content_box([numpy.random.default_rng(i).integers(0, 255, (180, 320)) for i in range(5)], 1280, 720))
        self.assertIn('smaller than a 1920x1200 edit: it will be enlarged 1.8x',
                      sizes.size_warning(1080, 674, (16, 10)))
        self.assertEqual(sizes.size_warning(1080, 1920, (9, 16)), '')
        self.assertIn('1920x1080', sizes.size_warning(1280, 720, None, '1920x1080'))
        with self.assertRaises(ValueError):
            framing.parse_subject('the man')

    def test_a_close_up_keeps_the_whole_head(self):
        # a face 0.39 of the picture tall in a vertical video, cut to 4:5: the crop moves up to keep the hair
        plan = framing.plan_crop(720, 1280, (4, 5), 'auto-face', [[(0.474, 0.427, 0.528, 0.387, 0.9)]] * 4)
        top = (0.427 - 0.387 * 0.7) * 1280
        self.assertLessEqual(plan['y'], top)
        self.assertNotIn('WARNING', plan['note'])

    def test_burned_in_text_is_kept_out(self):
        # a 16:9 news frame: a face at the right, a name bar beside it and a full-width strip at the bottom
        face = [[(0.62, 0.3, 0.1, 0.2, 0.9)]] * 6
        text = [[(0.0, 0.85, 1.0, 0.1), (0.7, 0.62, 0.25, 0.12)]] * 6
        plain = framing.plan_crop(1280, 720, (9, 16), 'auto-face', face)
        avoided = framing.plan_crop(1280, 720, (9, 16), 'auto-face', face, text=text)
        self.assertEqual(plain['h'], 720)                                 # the strip would be in it
        overlaps = lambda box: not (avoided['x'] + avoided['w'] <= box[0] * 1280 or avoided['x'] >= (box[0] + box[2]) * 1280
                                    or avoided['y'] + avoided['h'] <= box[1] * 720 or avoided['y'] >= (box[1] + box[3]) * 720)
        self.assertFalse(any(overlaps(box) for box in text[0]))  # beside the name bar, above the strip
        self.assertIn('burned-in text kept out: 100% of it', avoided['note'])
        self.assertIn('smaller to leave it out', avoided['note'])
        face_x = 0.62 * 1280
        self.assertTrue(avoided['x'] <= face_x <= avoided['x'] + avoided['w'])
        # text that cannot be left out without losing the face is reported, not hidden
        across = [[(0.0, 0.25, 1.0, 0.1)]] * 6   # a caption line right over the face
        stuck = framing.plan_crop(1280, 720, (9, 16), 'auto-face', face, text=across)
        self.assertIn('some text is still in the crop', stuck['note'])
        self.assertIn('no burned-in text found', framing.plan_crop(1280, 720, (9, 16), 'center', None, text=[[]] * 4)['note'])

    def test_aspect_values(self):
        self.assertEqual(framing.parse_aspect('9:16'), (9, 16))
        self.assertEqual(framing.parse_aspect('16x10'), (16, 10))
        self.assertIsNone(framing.parse_aspect('original'))
        for bad in ('wide', '0:1', '1:50'):
            with self.assertRaises(ValueError):
                framing.parse_aspect(bad)

    def test_face_model_is_checked(self):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp)
        opener = mock.Mock()
        opener.open.return_value.read.return_value = b'not the model'
        with mock.patch.dict(os.environ, {'HOME': tmp}), mock.patch.dict(os.environ, {'CUTTINGS_FACE_MODEL': ''}):
            os.environ.pop('CUTTINGS_FACE_MODEL')
            with self.assertRaises(RuntimeError):
                models.face_model(opener=opener)
            self.assertEqual(os.listdir(os.path.join(tmp, '.cache', 'cuttings')), [])  # nothing kept
