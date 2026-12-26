"""Framing a picture or clip in every shape: what a shape keeps, a clip's track, bars around a picture,
what stands out in a picture, overlays that may be cut."""
import random
import unittest

import pytest

pytest.importorskip('numpy')
pytest.importorskip('PIL')

import numpy  # noqa: E402
from PIL import Image, ImageDraw, ImageFilter  # noqa: E402

from cuttings.media import bars, broadcast, saliency, shapes, tracks  # noqa: E402


def textured(size, seed=1):
    """A picture with detail everywhere (so bars around it are plainly less detailed)."""
    rng = random.Random(seed)
    noise = Image.frombytes('L', size, bytes(rng.randrange(256) for _ in range(size[0] * size[1])))
    picture = noise.filter(ImageFilter.GaussianBlur(1.5)).convert('RGB')
    draw = ImageDraw.Draw(picture)          # large light and dark areas: a blurred copy of it is not one colour
    draw.rectangle((0, 0, size[0] // 2, size[1]), fill=(30, 30, 40))
    draw.rectangle((size[0] // 2, 0, size[0], size[1]), fill=(220, 215, 200))
    draw.rectangle((size[0] // 4, size[1] // 2 - 6, size[0] * 3 // 4, size[1] // 2 + 6), fill='white')
    return Image.blend(picture, noise.filter(ImageFilter.GaussianBlur(1.5)).convert('RGB'), 0.4)


def framed(picture, bar, size=(540, 960)):
    """picture across a tall frame, over black bars or a blurred, enlarged copy of itself."""
    inner = picture.resize((size[0], size[0] * picture.size[1] // picture.size[0]))
    if bar == 'blurred':
        back = picture.resize((size[1] * picture.size[0] // picture.size[1], size[1])).filter(ImageFilter.GaussianBlur(24))
        back = back.crop(((back.size[0] - size[0]) // 2, 0, (back.size[0] + size[0]) // 2, size[1]))
    else:
        back = Image.new('RGB', size, bar)
    back.paste(inner, (0, (size[1] - inner.size[1]) // 2))
    return back


def grey(picture):
    return numpy.asarray(picture.convert('L'))


class TestShapes(unittest.TestCase):

    def test_what_a_shape_keeps(self):
        self.assertEqual(shapes.parse('9:16, 16x9'), ['9:16', '16:9'])
        with self.assertRaises(ValueError):
            shapes.parse(['3:2'])
        self.assertEqual([shapes.orientation(*s) for s in ((1080, 1920), (1920, 1080), (1000, 1050))],
                         ['portrait', 'landscape', 'square'])
        self.assertEqual(shapes.of_size((1080, 1920)), '9:16')
        wide = shapes.fill(1920, 1080, '9:16')                     # a landscape picture in a tall frame
        self.assertEqual((wide['fills'], wide['kept_width'], wide['soft']), (False, 608, True))
        tall = shapes.fill(2160, 3840, '9:16')
        self.assertEqual((tall['fills'], tall['soft']), (True, False))
        # the face and shoulders fit the tall crop of a 4K frame: it fills, and stays sharp
        self.assertTrue(shapes.fill(3840, 2160, '9:16', (0.4, 0.1, 0.25, 0.8))['fills'])
        self.assertFalse(shapes.fill(3840, 2160, '9:16', (0.1, 0.1, 0.8, 0.8))['fills'])

    def test_small_for_a_shape(self):
        lines = shapes.small_for(640, 960, ['9:16', '16:9'])
        self.assertEqual(len(lines), 1)                               # it does not fill 16:9 at all: not "soft"
        self.assertIn('9:16: filling keeps a part 540 px wide, under the 1080 px', lines[0])
        self.assertEqual(shapes.small_for(2160, 3840, ['9:16']), [])

    def test_what_fills_a_tall_frame(self):
        self.assertTrue(shapes.fills({'width': 1080, 'height': 1920}, '9:16'))
        self.assertFalse(shapes.fills({'width': 1920, 'height': 1080}, '9:16'))
        self.assertTrue(shapes.fills({'width': 2560, 'height': 9000, 'pair': {'device': 'phone'}}, '9:16'))
        self.assertIsNone(shapes.fills({'url': 'https://example.org/v'}, '9:16'))
        self.assertTrue(shapes.fills({'url': 'https://www.youtube.com/shorts/abcdefghijk'}, '9:16'))
        still = {'width': 1920, 'height': 1080, 'track': {'samples': [{'subject': [0.4, 0.1, 0.2, 0.8]}]}}
        self.assertTrue(shapes.fills(still, '9:16'))                  # the crop can stay on the subject
        self.assertFalse(shapes.fills(dict(still, track={'samples': [{'subject': [0.1, 0.1, 0.7, 0.8]}]}), '9:16'))
        # a 16:9 picture inside a 9:16 frame: what is framed is the picture, not the frame
        self.assertFalse(shapes.fills({'width': 1080, 'height': 1920, 'inner_picture': {'box': [0, 0.34, 1, 0.32]}}, '9:16'))


class TestTrack(unittest.TestCase):

    def face(self, cx, cy=0.3, w=0.1, h=0.2):
        return (cx, cy, w, h, 0.95)

    def test_a_person_is_followed_and_is_new_after_a_cut(self):
        samples = [(0.0, [self.face(0.30)]), (0.5, [self.face(0.36)]), (1.0, [self.face(0.42)]),
                   (1.5, [self.face(0.44)]), (2.0, [])]
        track = tracks.build(samples, cuts=[1.2], subjects={2.0: [0.5, 0.5, 0.2, 0.2]})
        self.assertEqual([[f['person'] for f in row['faces']] for row in track['samples']],
                         [['p1'], ['p1'], ['p1'], ['p2'], []])        # the same place after the cut: another person
        self.assertEqual([row['shot'] for row in track['samples']], [0, 0, 0, 1, 1])
        first = track['samples'][0]
        self.assertEqual(first['faces'][0]['box'], [0.25, 0.2, 0.1, 0.2])
        self.assertEqual((first['subject'], first['subject_from']), ([0.15, 0.12, 0.3, 0.68], 'the largest face'))
        self.assertEqual((track['samples'][4]['subject'], track['samples'][4]['subject_from']),
                         ([0.5, 0.5, 0.2, 0.2], 'saliency'))
        self.assertEqual(track['main'], 'p1')
        self.assertIn('5 samples every 0.5 s; a face in 4', tracks.summary(track))

    def test_the_speaker_is_the_face_alone_while_words_are_said(self):
        alone = [(t / 2.0, [self.face(0.5)]) for t in range(6)]
        track = tracks.build(alone, spoken=[0.2, 0.9, 1.6, 2.3])
        self.assertEqual(track['speaker'], 'p1')
        two = [(t / 2.0, [self.face(0.3), self.face(0.7)]) for t in range(6)]
        track = tracks.build(two, spoken=[0.2, 0.9, 1.6])
        self.assertIsNone(track['speaker'])
        self.assertIn('several faces', track['speaker_why'])
        self.assertIn('no words', tracks.build(alone)['speaker_why'])
        self.assertIn('a voice over pictures', tracks.build([(0.0, []), (0.5, [])], spoken=[0.1])['speaker_why'])

    def test_sample_times(self):
        self.assertEqual(tracks.steps(2.1), (0.5, [0.0, 0.5, 1.0, 1.5, 2.0]))
        step, times = tracks.steps(600.0)
        self.assertEqual((step, len(times)), (1.0, 601))               # a long clip is sampled further apart


class TestBarsAndSubject(unittest.TestCase):

    def test_bars_added_around_a_picture(self):
        picture = textured((960, 540))
        for bar, kind in (('blurred', 'blurred'), ('black', 'flat'), ('white', 'flat')):
            found = bars.inner_picture([grey(framed(picture, bar))])
            self.assertEqual((found['bars'], found['sides']), (kind, 'top and bottom'), bar)
            self.assertAlmostEqual(found['box'][1], (960 - 303) / 2.0 / 960, delta=0.01)
            self.assertAlmostEqual(found['box'][3], 303 / 960.0, delta=0.015)
        sides = bars.inner_picture([grey(framed(picture, 'black')).T])
        self.assertEqual(sides['sides'], 'left and right')

    def test_a_picture_without_bars(self):
        self.assertIsNone(bars.inner_picture([grey(textured((960, 540)))]))
        sky = Image.new('RGB', (960, 540), (120, 160, 220))             # a calm sky over a detailed land: one edge
        sky.paste(textured((960, 270), 3), (0, 270))
        self.assertIsNone(bars.inner_picture([grey(sky)]))
        self.assertIsNone(bars.inner_picture([]))

    def test_what_stands_out(self):
        rng = random.Random(4)
        back = Image.frombytes('L', (320, 200), bytes(100 + rng.randrange(30) for _ in range(320 * 200)))
        back = back.filter(ImageFilter.GaussianBlur(2))
        ImageDraw.Draw(back).ellipse((220, 40, 280, 100), fill=250)
        x, y, w, h = saliency.subject_box(numpy.asarray(back))
        self.assertTrue(x < 250 / 320.0 < x + w and y < 70 / 200.0 < y + h)   # the spot is inside the box
        self.assertLess(w * h, 0.25)
        self.assertIsNone(saliency.subject_box(numpy.full((200, 320), 90, numpy.uint8)))


class TestPictureOverlays(unittest.TestCase):

    def test_what_may_be_cut(self):
        lines = [{'text': '© Reuters / Jane Roe', 'box': [0.3, 0.5, 0.3, 0.04], 'confidence': 0.9},
                 {'text': 'NEWS 24', 'box': [0.85, 0.03, 0.1, 0.05], 'confidence': 0.9},
                 {'text': 'Markets fall for a third day', 'box': [0.05, 0.9, 0.7, 0.05], 'confidence': 0.9},
                 {'text': 'European Parliament', 'box': [0.3, 0.3, 0.4, 0.08], 'confidence': 0.9}]
        found = broadcast.picture_overlays(lines)
        self.assertEqual([(o['kind'], o['can_cut']) for o in found],
                         [('watermark', True), ('logo', True), ('caption', True)])   # the backdrop is the scene
        self.assertEqual(found[1]['box'], [0.85, 0.03, 0.1, 0.05])
