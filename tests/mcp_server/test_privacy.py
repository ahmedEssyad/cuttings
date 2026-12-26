"""The do-not-show list and blurred faces."""

import json
import os
import unittest
from unittest import mock

import pytest

from mcp.server.mcpserver.exceptions import ToolError

pytest.importorskip('mcp')

from cuttings.mcp_server import links, transcripts  # noqa: E402
from cuttings.mcp_server.tools import clip, download, pages, privacy, search  # noqa: E402
from cuttings.media import face_blur, mentions, models  # noqa: E402
from tests.mcp_server import test_video_tools  # noqa: E402
from tests.media import test_transcripts  # noqa: E402


# ------------------------------------------------------------------ #21 do-not-show list and blurred faces
PEOPLE = [{'name': 'Jane Doe', 'aliases': ['J. Doe', 'جين دو']}, {'name': 'Ann Lee', 'aliases': []}]


class TestDoNotShowMatching(unittest.TestCase):

    def test_names_in_text(self):
        text = "JANE DOE's lawyer spoke. Later, j. doe left; ann lee? Annual results; Mr Doe declined."
        self.assertEqual(mentions.mentions(text, PEOPLE), {'Jane Doe': 2, 'Ann Lee': 1})
        self.assertEqual(mentions.mentions('قالت جين دو للصحفيين', PEOPLE), {'Jane Doe': 1})  # another script
        self.assertEqual(mentions.mentions('Annual Leeds report, Doe-eyed', PEOPLE), {})     # whole words only
        self.assertEqual(mentions.mentions('https://news.example.com/2026/jane-doe-arrested', PEOPLE), {'Jane Doe': 1})

    def test_names_said_in_a_transcript(self):
        words = [(0.0, 0.3, 'Today'), (0.4, 0.7, 'Jane'), (0.7, 1.0, "Doe's"), (1.1, 1.5, 'case.'),
                 (9.0, 9.2, 'Jane'), (9.2, 9.6, 'Doe'), (12.0, 12.3, 'Ann.')]
        self.assertEqual(mentions.mention_times(words, PEOPLE), {'Jane Doe': [0.4, 9.0]})


class TestFaceBlur(unittest.TestCase):

    def blur_with(self, detections):
        import numpy
        blur = object.__new__(face_blur.FaceBlur)
        import cv2
        blur.cv2, blur.scale, blur.hold, blur.history, blur.frames, blur.frames_with_faces = cv2, 1.0, 3, [], 0, 0
        found = iter(detections)
        blur.boxes = lambda frame: next(found)
        frames = []
        for _ in detections:
            frame = numpy.zeros((200, 300, 3), numpy.uint8)
            frame[:, ::2] = 255  # stripes: blurring makes them grey
            frames.append(blur(frame))
        return blur, frames

    def test_faces_are_blurred_and_stay_blurred_when_detection_misses(self):
        pytest.importorskip('cv2')
        box = (100.0, 60.0, 60.0, 70.0)
        blur, frames = self.blur_with([[box], [], [], [], []])
        changed = lambda f: f[95, 128].tolist() not in ([0, 0, 0], [255, 255, 255])
        self.assertEqual([changed(f) for f in frames], [True, True, True, False, False])  # held for 3 frames
        self.assertEqual(frames[0][5, 4].tolist(), [255, 255, 255])                        # rest untouched
        self.assertEqual((blur.frames, blur.frames_with_faces), (5, 1))


class TestDoNotShowTool(test_video_tools.ToolTest):

    def setUp(self):
        super().setUp()
        privacy.do_not_show('add', 'Jane Doe', aliases=['J. Doe'], note='private person')

    def test_list_add_remove(self):
        self.assertIn('Jane Doe (also: J. Doe) - private person', privacy.do_not_show('list'))
        privacy.do_not_show('add', 'jane doe', aliases=['Janie'])  # same person: aliases merged
        self.assertIn('(also: J. Doe, Janie)', privacy.do_not_show())
        privacy.do_not_show('remove', 'Jane Doe')
        self.assertIn('empty', privacy.do_not_show())
        with self.assertRaises(ToolError):
            privacy.do_not_show('remove', 'Nobody')

    def test_download_skips_flagged_results_unless_included(self):
        cache = os.path.join(self.tmp, 'cached.part')
        from PIL import Image as PILImage
        PILImage.new('RGB', (8, 8)).save(cache, 'PNG')
        self.session.results['img-1'] = {'id': 'img-1', 'type': 'image', 'url': 'https://x.org/a/p.png', 'format': 'png',
                                         'query': 'q', 'cached_file': cache, 'title': 'Jane Doe at the court',
                                         'page': 'https://x.org/story'}
        text = download.download(['img-1'])
        self.assertIn('skipped - mentions Jane Doe', text)
        self.assertFalse(os.path.exists(os.path.join(self.tmp, 'test', 'images')) and os.listdir(os.path.join(self.tmp, 'test', 'images')))
        text = download.download(['img-1'], include_flagged=True)
        self.assertIn('saved', text)
        self.assertEqual(self.manifest()[-1]['do_not_show'], ['Jane Doe'])

    def test_search_rows_are_flagged(self):
        results = [{'title': 'Interview with J. Doe', 'url': 'https://www.youtube.com/watch?v=a', 'site': 'YouTube'},
                   {'title': 'Market update', 'url': 'https://www.youtube.com/watch?v=b', 'site': 'YouTube'}]
        with mock.patch.object(self.session, 'google_search', return_value=results), \
                mock.patch.object(links, 'look_up_links', return_value=None), \
                mock.patch.object(self.session, 'browser_lock', return_value=mock.MagicMock()), \
                mock.patch.object(self.session.images, 'open_url', side_effect=Exception('offline')):
            text = search.search_videos('q')[0]
        first, second = [l for l in text.split('\n') if l.startswith('vid-')]
        self.assertTrue(first.endswith('[do-not-show: Jane Doe]'))
        self.assertNotIn('do-not-show', second)

    def test_article_and_transcript_warnings_and_check(self):
        self.session.articles['https://n.example/a'] = ('Title: T\nStatus: ok', 'Officials said Jane Doe and J. Doe were...')
        self.assertIn('Do-not-show: the article mentions Jane Doe (2 times)', pages.read_article('https://n.example/a'))
        data = {'source': '/v.mp4', 'duration': 20, 'language': 'en', 'model': 'm', 'lines': [{'start': 9, 'end': 10, 'text': 'Jane Doe'}],
                'words': [[9.0, 9.3, 'Jane'], [9.3, 9.6, 'Doe']]}
        self.assertIn('Do-not-show: Jane Doe is named at 0:09', transcripts.transcript_text(data))
        os.makedirs(os.path.join(self.tmp, 'test', 'transcripts'), exist_ok=True)
        with open(os.path.join(self.tmp, 'test', 'transcripts', 'v.json'), 'w') as f:
            json.dump(data, f)
        with open(os.path.join(self.tmp, 'test', 'manifest.json'), 'w') as f:
            json.dump([{'type': 'quote', 'file': '/q.png', 'quote': 'as J. Doe said'}, {'type': 'image', 'file': '/i.png', 'title': 'a cat'}], f)
        report = privacy.do_not_show('check')
        self.assertIn('- quote /q.png: Jane Doe', report)
        self.assertIn('- said in v.mp4: Jane Doe at 0:09', report)
        self.assertNotIn('/i.png', report)


@unittest.skipUnless(test_transcripts.HAVE_FFMPEG, 'needs ffmpeg')
class TestBlurredClip(test_video_tools.TestVideoToolsWithFfmpeg):

    def test_blur_faces_clip(self):
        pytest.importorskip('cv2')
        calls = []

        class FakeBlur:
            def __init__(self, model, width, height):
                calls.append((width, height))
                self.frames = self.frames_with_faces = 0

            def __call__(self, frame):
                self.frames += 1
                frame[:] = 0  # visible proof the frames went through
                return frame
        with mock.patch.object(face_blur, 'FaceBlur', FakeBlur), mock.patch.object(models, 'face_model', return_value='m'):
            result = clip.cut_clip('vid-1', 1, 3, aspect='9:16', blur_faces=True)
        self.assertEqual(calls, [(202, 360)])
        self.assertIn('a face was found in 0 of 50 frames', result[0])
        path = result[0].split('Saved ')[1].split(' (')[0]
        info = self.probe(path)
        self.assertAlmostEqual(float(info['format']['duration']), 2.0, delta=0.15)
        self.assertIn('audio', [x['codec_type'] for x in info['streams']])
        self.assertTrue(self.manifest()[-1]['faces_blurred'])

    def test_name_said_in_the_clip_is_reported(self):
        self.transcribed()
        privacy.do_not_show('add', 'Jensen')
        result = clip.cut_clip('vid-1', 0.5, 2)
        self.assertIn('Do-not-show: Jensen is named in this clip at 0:01', result[0])
        self.assertEqual(self.manifest()[-1]['do_not_show'], ['Jensen'])
