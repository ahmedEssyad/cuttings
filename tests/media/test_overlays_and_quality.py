"""Broadcast overlays, source quality and short pieces."""

import unittest

import pytest

pytest.importorskip('mcp')

from cuttings.mcp_server import clip_analysis, formatting  # noqa: E402
from cuttings.media import broadcast, footage_quality  # noqa: E402


def line(text, box, confidence=1.0):
    return {'text': text, 'box': box, 'confidence': confidence}


class TestBroadcastOverlays(unittest.TestCase):
    """Text read in frames sampled every 0.5 s (as Vision reads it: logos differently each time)."""

    def samples(self):
        out = []
        for i in range(12):
            t = 120.0 + i * 0.5
            lines = [line(['SpaceX', 'Spacex', 'Space>'][i % 3], (0.0, 0.05, 0.07, 0.03), 0.5),   # a corner logo
                     line('AMERICAN ASTRONOMICAL SOCIETY', (0.2, 0.1, 0.3, 0.07))]               # a backdrop
            if 6 <= i <= 9:
                lines.append(line('UP NEXT', (0.13, 0.5, 0.17, 0.06)))                           # a cue, mid-left
            if i >= 2:
                lines.append(line(['STARTUP', 'MECO', 'FAIRING'][i % 3], (0.3 + 0.1 * (i % 3), 0.95, 0.05, 0.03)))
            out.append((t + 0.25, lines))
        return out

    def test_cue_logo_and_strip_found_backdrop_left_out(self):
        found = broadcast.broadcast_overlays(self.samples(), 0.5)
        kinds = dict((o['kind'], o) for o in found)
        self.assertEqual(sorted(kinds), ['cue', 'logo', 'ticker'])
        self.assertEqual(kinds['cue']['text'], 'UP NEXT')
        self.assertEqual(kinds['cue']['spans'], [(123.0, 125.0)])
        self.assertEqual(kinds['logo']['spans'], [(120.0, 126.0)])
        self.assertNotIn('ASTRONOMICAL', ' '.join(o['text'] for o in found))

    def test_clean_range_avoids_temporary_overlays_not_the_logo(self):
        found = broadcast.broadcast_overlays(self.samples(), 0.5)
        clean = broadcast.clean_ranges(found, 120.0, 126.0)
        # the strip runs from 121 s, the cue 123-125 s: the longest free part is before the strip
        self.assertEqual(clean[0], (120.0, 121.0))
        only_cue = [o for o in found if o['kind'] != 'ticker']
        self.assertEqual(broadcast.clean_ranges(only_cue, 120.0, 126.0)[0], (120.0, 123.0))

    def test_cues_in_other_languages_and_not_inside_words(self):
        for text in ('EN DIRECT', 'Breaking News', 'عاجل', 'ÚLTIMA HORA', 'Live'):
            self.assertTrue(broadcast.OVERLAY_CUES.search(text), text)
        for text in ('Olive oil prices', 'Deliver on time', 'Livestock'):
            self.assertFalse(broadcast.OVERLAY_CUES.search(text), text)

    def test_reply_line_names_place_kind_and_times(self):
        cue = [o for o in broadcast.broadcast_overlays(self.samples(), 0.5) if o['kind'] == 'cue'][0]
        self.assertEqual(broadcast.overlay_line(cue, clock=formatting.clock_tenths),
                         '"UP NEXT" (a broadcast cue) middle-left, 2:03.0-2:05.0')

    def test_picture_logo_is_a_still_sharp_corner_in_a_moving_picture(self):
        import numpy
        rng = numpy.random.default_rng(1)
        frames = []
        for _ in range(8):
            frame = rng.integers(0, 255, (90, 160)).astype(numpy.uint8)   # everything moves...
            frame[5:15, 140:155] = 0
            frame[8:12, 143:152] = 255                                     # ...but a sharp mark top-right
            frames.append(frame)
        marks = broadcast.static_marks(frames)
        self.assertEqual(len(marks), 1)
        self.assertGreater(marks[0][0], 0.8)
        self.assertLess(marks[0][1], 0.2)
        still = [numpy.full((90, 160), 100, numpy.uint8)] * 8            # a still camera: nothing to tell
        self.assertEqual(broadcast.static_marks(still), [])


class TestSourceQuality(unittest.TestCase):

    def test_detail_of_a_blown_up_picture(self):
        import cv2
        import numpy
        # a picture with a natural spread of detail (1/f, like a photo or a camera frame)
        rng = numpy.random.default_rng(2)
        fy, fx = numpy.fft.fftfreq(540)[:, None], numpy.fft.rfftfreq(960)[None, :]
        f = numpy.sqrt(fx ** 2 + fy ** 2)
        f[0, 0] = 1
        sharp = numpy.fft.irfft2((rng.normal(size=f.shape) + 1j * rng.normal(size=f.shape)) / f, s=(540, 960))
        sharp = ((sharp - sharp.min()) / (sharp.max() - sharp.min()) * 255).astype(numpy.uint8)
        self.assertEqual(footage_quality.detail_size([sharp]), 1.0)
        small = cv2.resize(sharp, (320, 180), interpolation=cv2.INTER_AREA)
        blown = cv2.resize(small, (960, 540), interpolation=cv2.INTER_CUBIC)
        self.assertLessEqual(footage_quality.detail_size([blown]), clip_analysis.UPSCALED_SHARE)
        self.assertIsNone(footage_quality.detail_size([numpy.zeros((540, 960), numpy.uint8)]))   # a black screen

    def test_video_call_tiles_and_webcam(self):
        import numpy
        tiles = [[(0.25, 0.4, 0.12, 0.2, 0.9), (0.75, 0.4, 0.11, 0.2, 0.9)]] * 6
        label, reasons = footage_quality.call_like(tiles)
        self.assertTrue(label.startswith('video call'))
        still = [numpy.full((90, 160), 80, numpy.uint8)] * 6
        webcam = [[(0.5, 0.42, 0.22, 0.35, 0.95)]] * 6
        label, reasons = footage_quality.call_like(webcam, still, detail=0.375, short_side=1080)
        self.assertEqual(label, 'webcam or video call, likely')
        # a presenter in a sharp studio shot with a moving camera is not a call
        moving = [numpy.random.default_rng(i).integers(0, 255, (90, 160)).astype(numpy.uint8) for i in range(6)]
        self.assertIsNone(footage_quality.call_like(webcam, moving, detail=1.0, short_side=1080)[0])
        self.assertIsNone(footage_quality.call_like([[], [], []])[0])

    def test_quality_text(self):
        text = footage_quality.quality_text({'width': 1920, 'height': 1080, 'real_detail': 405, 'upscaled': True,
                                         'call': 'webcam or video call, likely', 'call_reasons': ['one face'],
                                         'overlays': ['logo "WFAA"']})
        self.assertIn('1920x1080 file', text)
        self.assertIn('real detail about 405p (blown up', text)
        self.assertIn('webcam or video call, likely: one face', text)
        self.assertIn('burned-in overlays: logo "WFAA"', text)
        self.assertIn('no burned-in overlays seen', footage_quality.quality_text({'width': 1, 'height': 1, 'overlays': []}))


class TestShortPieces(unittest.TestCase):

    def test_middle_of_each_shot_never_across_a_cut_or_overlay(self):
        pieces = footage_quality.short_pieces(30.0, [4.0, 5.0, 12.0, 20.0], avoid=[(13.0, 15.0)], count=10)
        for a, b in pieces:
            self.assertLessEqual(b - a, 1.5 + 1e-6)
            self.assertGreaterEqual(b - a, 1.0 - 1e-6)
            self.assertFalse(any(a < cut < b for cut in (4.0, 5.0, 12.0, 20.0)))
            self.assertFalse(a < 15.0 and 13.0 < b)
        self.assertNotIn(True, [4.0 <= a and b <= 5.0 for a, b in pieces])  # a 1 s shot is too short
        # shots 0-4, 5-12, 12-20 (its middle, 15.25-16.75, is after the overlay) and 20-30
        self.assertEqual(len(pieces), 4)

    def test_a_long_single_shot_gives_a_piece_about_every_12_seconds_and_count_spreads(self):
        pieces = footage_quality.short_pieces(120.0, [], count=40)
        self.assertEqual(len(pieces), 9)
        self.assertLess(pieces[0][0], 12)
        self.assertEqual(len(footage_quality.short_pieces(120.0, [], count=4)), 4)
