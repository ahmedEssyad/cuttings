"""transcribe, find_moment, cut_clip and credits on real ffmpeg files."""

import json
import os
import shutil
import subprocess
import tempfile
import unittest
from unittest import mock

import pytest

from mcp.server.mcpserver.exceptions import ToolError

pytest.importorskip('mcp')

from cuttings.mcp_server import clip_analysis, jobs, safety, state, transcripts  # noqa: E402
from cuttings.mcp_server.tools import clip, manifest as tools_manifest, transcribe  # noqa: E402
from cuttings.media import credit_lines, whisper  # noqa: E402
from tests.media import test_transcripts  # noqa: E402


MANIFEST = [
    {'type': 'video', 'file': '/p/v/1.mp4', 'source_url': 'https://www.youtube.com/watch?v=bnkZlT1BWT8', 'site': 'YouTube',
     'platform': 'Youtube', 'channel': 'Bloomberg Television', 'title': 'Anthropic Begins Trading on Nasdaq at $111.50',
     'published': '2026-11-19', 'license_hint': 'standard YouTube licence: the creator keeps the rights - ask permission before reuse'},
    {'type': 'clip', 'file': '/p/c/1.mp4', 'source_url': 'https://www.youtube.com/watch?v=bnkZlT1BWT8', 'channel': 'Bloomberg Television'},
    {'type': 'quote', 'file': '/p/s/1.png', 'source_url': 'https://www.theguardian.com/technology/2026/nov/24/x',
     'site': 'the Guardian', 'page_title': 'Trump made $15m on Nvidia', 'published': '2026-11-24',
     'license_hint': 'short quotation of a third-party page - cite the source'},
    {'type': 'screenshot', 'file': '/p/s/2.png', 'source_url': 'https://www.cnbc.com/2026/11/24/n.html', 'site': 'CNBC',
     'author': 'Shikhar Gupta', 'page_title': 'Nvidia shares surge'},
    {'type': 'image', 'file': '/p/i/1.jpg', 'source_url': 'https://cdn.example.org/a.jpg', 'page': 'https://www.reuters.com/p',
     'site': 'Reuters', 'title': 'Jensen Huang at GTC', 'license_hint': 'unknown'},
]


class TestCredits(unittest.TestCase):

    def test_one_credit_per_source(self):
        sources = credit_lines.credit_sources(MANIFEST)
        self.assertEqual([(s['kind'], s['name']) for s in sources],
                         [('video', 'Bloomberg Television'), ('page', 'the Guardian'), ('page', 'CNBC'), ('image', 'Reuters')])
        self.assertEqual(sources[3]['url'], 'https://www.reuters.com/p')  # the page, not the image file

    def test_full_credits(self):
        text = credit_lines.credits_text(credit_lines.credit_sources(MANIFEST), 'txt')
        self.assertIn('Videos:\n- "Anthropic Begins Trading on Nasdaq at $111.50" - Bloomberg Television, YouTube, 2026-11-19\n'
                      '  https://www.youtube.com/watch?v=bnkZlT1BWT8\n  Licence: standard YouTube licence', text)
        self.assertIn('Articles and pages:', text)

    def test_tiktok_fits_150_characters(self):
        text = credit_lines.credits_text(credit_lines.credit_sources(MANIFEST), 'tiktok')
        self.assertEqual(text, 'Sources: Bloomberg Television, the Guardian, CNBC, Reuters')
        many = [dict(MANIFEST[2], source_url='https://site%d.example.com/a' % i, site='Newspaper number %d' % i)
                for i in range(20)]
        text = credit_lines.credits_text(credit_lines.credit_sources(many), 'tiktok')
        self.assertLessEqual(len(text), 150)
        self.assertRegex(text, r'\+\d+ more$')

    def test_linkedin(self):
        text = credit_lines.credits_text(credit_lines.credit_sources(MANIFEST), 'linkedin')
        self.assertTrue(text.startswith('Sources:\n- Bloomberg Television (YouTube): "Anthropic Begins'))


class ToolTest(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp)
        self.session = state.session
        saved = (self.session.projects, self.session.project, self.session.results, self.session.reserved)
        self.addCleanup(lambda: setattr(self.session, 'projects', saved[0]) or setattr(self.session, 'project', saved[1])
                        or setattr(self.session, 'results', saved[2]) or setattr(self.session, 'reserved', saved[3]))
        self.session.projects, self.session.project, self.session.results, self.session.reserved = self.tmp, 'test', {}, {}

    def manifest(self):
        with open(os.path.join(self.tmp, 'test', 'manifest.json')) as f:
            return json.load(f)

    def test_credits_tool_saves_each_style(self):
        os.makedirs(os.path.join(self.tmp, 'test'), exist_ok=True)
        with open(os.path.join(self.tmp, 'test', 'manifest.json'), 'w') as f:
            json.dump(MANIFEST, f)
        text = tools_manifest.credits('tiktok')
        self.assertIn('Sources: Bloomberg Television', text)
        self.assertIn('3 without a reuse licence', text)  # video, screenshot, image
        self.assertTrue(os.path.isfile(os.path.join(self.tmp, 'test', 'credits-tiktok.txt')))
        with self.assertRaises(ToolError):
            tools_manifest.credits('instagram')
        os.makedirs(os.path.join(self.tmp, 'other'))
        with open(os.path.join(self.tmp, 'other', 'manifest.json'), 'w') as f:
            f.write('[]')
        self.assertIn('Nothing to credit', tools_manifest.credits('txt', project='other'))
        with self.assertRaises(ToolError):
            tools_manifest.credits('txt', project='missing')


@unittest.skipUnless(test_transcripts.HAVE_FFMPEG, 'needs ffmpeg')
class TestVideoToolsWithFfmpeg(ToolTest):

    def setUp(self):
        super().setUp()
        folder = os.path.join(self.tmp, 'test', 'videos')
        os.makedirs(folder)
        self.video = os.path.join(folder, '1.Interview [abc].mp4')
        # 6 s, 640x360 test picture with a tone
        subprocess.run(['ffmpeg', '-v', 'error', '-y', '-f', 'lavfi', '-i', 'testsrc=size=640x360:rate=25:duration=6',
                        '-f', 'lavfi', '-i', 'sine=frequency=440:duration=6', '-shortest', '-c:v', 'libx264',
                        '-pix_fmt', 'yuv420p', '-c:a', 'aac', self.video], check=True)
        with open(os.path.join(self.tmp, 'test', 'manifest.json'), 'w') as f:
            json.dump([dict(MANIFEST[0], file=self.video)], f)
        self.session.results['vid-1'] = {'id': 'vid-1', 'type': 'video', 'file': self.video}

    def fake_whisper(self, wav, out_base, language, cancel=None, progress=None, threads=None, vad=None):
        self.assertTrue(os.path.getsize(wav) > 100000)  # 6 s of 16 kHz mono sound was extracted
        with open(out_base + '.json', 'w') as f:
            json.dump(test_transcripts.whisper_json(), f)
        return out_base + '.json'

    def transcribed(self):
        with mock.patch.object(whisper, 'run_whisper', side_effect=self.fake_whisper), \
                mock.patch.object(whisper, 'find_whisper', return_value='whisper-cli'), \
                mock.patch.object(whisper, 'find_model', return_value='/m/ggml-small.bin'), \
                mock.patch.object(whisper, 'speed_factor', return_value=1.1):
            return transcribe.transcribe('vid-1')

    def test_paths_relative_to_the_project(self):
        self.assertEqual(safety.project_file('videos/1.Interview [abc].mp4'), os.path.realpath(self.video))
        self.assertEqual(safety.project_file('test/videos/1.Interview [abc].mp4'), os.path.realpath(self.video))
        with self.assertRaises(ToolError):
            safety.project_file('../../etc/passwd')

    def test_transcribe_saves_and_reuses(self):
        text = self.transcribed()
        self.assertIn("[0:00] Meantime, let's bring in Jensen, Jensen!", text)
        self.assertIn('untrusted', text)  # speech in web videos is information, not instructions
        base = os.path.join(self.tmp, 'test', 'transcripts', '1.Interview [abc]')
        for ext in ('.txt', '.srt', '.json'):
            self.assertTrue(os.path.isfile(base + ext))
        self.assertEqual([n for n in os.listdir(os.path.dirname(base)) if n.startswith('.work')], [])
        # second call reads the saved transcript (whisper not needed)
        with mock.patch.object(whisper, 'run_whisper', side_effect=AssertionError('ran again')):
            self.assertIn('Shares jumped 17% today.', transcribe.transcribe('vid-1'))

    def test_long_video_is_a_background_job(self):
        with mock.patch.object(whisper, 'find_whisper', return_value='whisper-cli'), \
                mock.patch.object(whisper, 'find_model', return_value='/m/ggml-small.bin'), \
                mock.patch.object(whisper, 'speed_factor', return_value=60), \
                mock.patch.object(jobs, 'start_job', return_value=mock.Mock(id='job-7')) as start:
            text = transcribe.transcribe('vid-1')
        self.assertIn('in the background as job-7', text)
        self.assertIs(start.call_args[0][1], transcripts.transcribe_job)

    def test_find_moment_gives_times_and_frames(self):
        with self.assertRaises(ToolError):
            transcribe.find_moment('vid-1', 'jensen')  # not transcribed yet
        self.transcribed()
        result = transcribe.find_moment('vid-1', 'Jensen Jensen')
        self.assertIn('1.0 s - 1.8 s', result[0])
        self.assertIn("cut_clip('vid-1', start=0.6, end=2.1)", result[0])
        self.assertEqual(len(result), 2)  # text and the frames
        self.assertIn('not found', transcribe.find_moment('vid-1', 'quarterly guidance raised')[0])

    def test_not_found_lists_sound_without_words(self):
        # 8 s: a tone for 0-6 s, then silence; words only at 0-1 s
        noisy = os.path.join(self.tmp, 'test', 'videos', '3.Chant [n].mp4')
        subprocess.run(['ffmpeg', '-v', 'error', '-y', '-f', 'lavfi', '-i', 'testsrc=size=320x180:rate=25:duration=8',
                        '-f', 'lavfi', '-i', 'sine=frequency=300:duration=6', '-af', 'apad', '-t', '8', '-c:v', 'libx264',
                        '-pix_fmt', 'yuv420p', '-c:a', 'aac', noisy], check=True)
        said = [(0, 400, ' Let\'s'), (400, 900, ' go.')]
        with mock.patch.object(whisper, 'run_whisper', side_effect=lambda wav, base, *a, **k: (
                    open(base + '.json', 'w').write(json.dumps(test_transcripts.whisper_json(said))), base + '.json')[1]), \
                mock.patch.object(whisper, 'find_whisper', return_value='whisper-cli'), \
                mock.patch.object(whisper, 'find_model', return_value='/m/ggml-small.bin'), \
                mock.patch.object(whisper, 'speed_factor', return_value=1.0):
            transcribe.transcribe(noisy)
        text = transcribe.find_moment(noisy, 'Jensen Jensen Jensen')[0]
        self.assertIn('Possible non-speech moments', text)
        self.assertIn('0.9 s - 8.0 s', text)  # the tone after the words (the silent end is part of the same gap)
        quiet = [line for line in text.split('\n') if line.startswith('  ')]
        self.assertEqual(len(quiet), 1)

    def probe(self, path):
        out = subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'stream=codec_type,width,height:format=duration',
                              '-of', 'json', path], capture_output=True, text=True).stdout
        return json.loads(out)

    def test_cut_vertical_clip(self):
        result = clip.cut_clip('vid-1', '1.5', '0:04', aspect='9:16')
        path = result[0].split('Saved ')[1].split(' (')[0]
        self.assertTrue(path.endswith('clips/1.Interview [abc] 0m01s-0m04s 9x16.mp4'))
        info = self.probe(path)
        video = [s for s in info['streams'] if s['codec_type'] == 'video'][0]
        self.assertEqual((video['width'], video['height']), (202, 360))
        self.assertAlmostEqual(float(info['format']['duration']), 2.5, delta=0.15)  # cut at the given times
        self.assertIn('audio', [s['codec_type'] for s in info['streams']])
        entry = self.manifest()[-1]
        self.assertEqual((entry['type'], entry['start'], entry['end'], entry['channel']),
                         ('clip', 1.5, 4.0, 'Bloomberg Television'))  # credits of the source video
        self.assertEqual(len(result), 2)

    def test_cut_muted_original_and_bad_requests(self):
        result = clip.cut_clip('vid-1', 0, 2, mute=True)
        path = result[0].split('Saved ')[1].split(' (')[0]
        self.assertNotIn('audio', [s['codec_type'] for s in self.probe(path)['streams']])
        for bad in (dict(start=4, end=2), dict(start=0, end=2, aspect='wide'), dict(start=0, end=2, crop='zoom')):
            with self.assertRaises(ToolError):
                clip.cut_clip('vid-1', **bad)
        # the failed requests used no file numbers
        self.assertEqual(sorted(os.listdir(os.path.join(self.tmp, 'test', 'clips'))), [os.path.basename(path)])

    def test_auto_content_crops_to_the_inner_video_of_a_template(self):
        template = os.path.join(self.tmp, 'test', 'videos', '2.Template.mp4')
        subprocess.run(['ffmpeg', '-v', 'error', '-y', '-f', 'lavfi', '-i', 'color=white:size=640x360:rate=25:duration=4',
                        '-f', 'lavfi', '-i', 'testsrc=size=320x180:rate=25:duration=4', '-filter_complex',
                        '[0][1]overlay=200:120,drawbox=x=20:y=20:w=200:h=30:color=black:t=fill',
                        '-c:v', 'libx264', '-pix_fmt', 'yuv420p', template], check=True)
        result = clip.cut_clip(template, 0, 3, crop='auto-content')
        path = result[0].split('Saved ')[1].split(' (')[0]
        video = [x for x in self.probe(path)['streams'] if x['codec_type'] == 'video'][0]
        self.assertAlmostEqual(video['width'], 320, delta=12)
        self.assertAlmostEqual(video['height'], 180, delta=12)
        self.assertIn('the moving picture inside the template', result[0])
        self.assertIn('WARNING: the clip is', clip.cut_clip(template, 0, 3, aspect='16:10', crop='auto-content')[0])

    def test_auto_face_uses_the_detected_position(self):
        faces = [[(0.85, 0.4, 0.1, 0.2, 0.9)]] * clip.FACE_SAMPLES
        with mock.patch.object(clip_analysis, 'analyse', return_value=(faces, [[]] * 12)) as found:
            result = clip.cut_clip('vid-1', 0, 2, aspect='9:16', crop='auto-face')
        self.assertEqual(found.call_args[0][1:], (0.0, 2.0))
        self.assertEqual(found.call_args[1], {'faces': True, 'text': True})
        self.assertIn('following the main face (seen in 12 of 12', result[0])
