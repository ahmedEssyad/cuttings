"""whisper.cpp setup and transcript logic."""

import os
import shutil
import subprocess
import tempfile
import unittest
from unittest import mock

import pytest

import sys
import platform
from mcp.server.mcpserver.exceptions import ToolError

pytest.importorskip('mcp')

from cuttings.mcp_server import transcripts  # noqa: E402
from cuttings.media import timed_words, whisper  # noqa: E402


HAVE_FFMPEG = bool(shutil.which('ffmpeg') and shutil.which('ffprobe'))
# whisper.cpp's JSON with -ml 1 -sow: one word per segment, times in milliseconds
SAID = [(0, 400, ' Meantime,'), (560, 820, " let's"), (820, 920, ' bring'), (920, 1010, ' in'),
        (1010, 1190, ' Jensen'), (1190, 1300, ','), (1300, 1700, ' Jensen'), (1700, 1750, '!'),
        (2600, 2700, ' [BLANK_AUDIO]'), (2800, 3100, ' Shares'), (3100, 3400, ' jumped'), (3400, 3600, ' 17%'),
        (3600, 3900, ' today.')]


def whisper_json(said=SAID, language='en'):
    return {'result': {'language': language},
            'transcription': [{'offsets': {'from': a, 'to': b}, 'text': t} for a, b, t in said]}


class TestTranscriptLogic(unittest.TestCase):

    def test_words_markers_and_punctuation(self):
        words = timed_words.words_from_whisper(whisper_json())
        self.assertEqual([w for _, _, w in words][:6], ['Meantime,', "let's", 'bring', 'in', 'Jensen,', 'Jensen!'])
        self.assertNotIn('[BLANK_AUDIO]', [w for _, _, w in words])  # markers are not speech
        self.assertEqual(words[4][:2], (1.01, 1.3))                 # the comma extends the word before

    def test_lines_break_at_pauses_and_sentences(self):
        lines = timed_words.group_lines(timed_words.words_from_whisper(whisper_json()))
        self.assertEqual([l['text'] for l in lines], ["Meantime, let's bring in Jensen, Jensen!", 'Shares jumped 17% today.'])
        self.assertEqual((lines[1]['start'], lines[1]['end']), (2.8, 3.9))
        self.assertIn('00:00:02,800 --> 00:00:03,900\nShares jumped 17% today.', timed_words.to_srt(lines))

    def test_find_phrase_ignores_punctuation_and_case(self):
        words = timed_words.words_from_whisper(whisper_json())
        found = timed_words.find_phrase(words, 'jensen jensen')
        self.assertEqual((found[0]['start'], found[0]['end'], found[0]['score']), (1.01, 1.75, 1.0))

    def test_find_phrase_tolerates_a_misheard_word(self):
        words = timed_words.words_from_whisper(whisper_json())
        found = timed_words.find_phrase(words, 'shares jumped 70% today')  # "17" heard as "70"
        self.assertEqual(found[0]['start'], 2.8)
        self.assertGreater(found[0]['score'], 0.8)
        self.assertEqual(timed_words.find_phrase(words, 'completely unrelated words here'), [])

    def test_times(self):
        self.assertEqual(timed_words.parse_time('1:23.5'), 83.5)
        self.assertEqual(timed_words.parse_time('0:01:00'), 60)
        self.assertEqual(timed_words.parse_time(12), 12.0)
        with self.assertRaises(ValueError):
            timed_words.parse_time('1 minute')

    def test_language_names_become_whisper_codes(self):
        self.assertEqual(transcripts.whisper_language('French'), 'fr')
        self.assertEqual(transcripts.whisper_language('he'), 'he')       # Google writes Hebrew as iw
        self.assertEqual(transcripts.whisper_language('zh-CN'), 'zh')
        self.assertEqual(transcripts.whisper_language('auto'), 'auto')
        with self.assertRaises(ToolError):
            transcripts.whisper_language('Klingon')


class TestWhisperSetup(unittest.TestCase):

    def test_gpu_only_on_apple_silicon_by_default(self):
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop('CUTTINGS_WHISPER_GPU', None)
            with mock.patch.object(sys, 'platform', 'darwin'), \
                    mock.patch.object(platform, 'machine', return_value='x86_64'):
                self.assertFalse(whisper.use_gpu())  # Intel Macs: Metal gave empty transcripts
            with mock.patch.object(sys, 'platform', 'darwin'), \
                    mock.patch.object(platform, 'machine', return_value='arm64'):
                self.assertTrue(whisper.use_gpu())
        with mock.patch.dict(os.environ, {'CUTTINGS_WHISPER_GPU': '0'}):
            self.assertFalse(whisper.use_gpu())

    def test_model_choice(self):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp)
        for name in ('ggml-small.bin', 'ggml-large-v3-turbo.bin', 'ggml-base.en.bin'):
            open(os.path.join(tmp, name), 'w').close()
        with mock.patch.object(whisper, 'MODEL_DIRS', (tmp,)), mock.patch.dict(os.environ, {'CUTTINGS_WHISPER_MODEL': ''}):
            with mock.patch.object(whisper, 'use_gpu', return_value=False):
                self.assertTrue(whisper.find_model().endswith('ggml-small.bin'))
            with mock.patch.object(whisper, 'use_gpu', return_value=True):
                self.assertTrue(whisper.find_model().endswith('ggml-large-v3-turbo.bin'))
        with mock.patch.object(whisper, 'MODEL_DIRS', (tmp,)), mock.patch.dict(os.environ, {'CUTTINGS_WHISPER_MODEL': 'large-v3-turbo'}):
            self.assertTrue(whisper.find_model().endswith('ggml-large-v3-turbo.bin'))

    def test_whisper_runs_without_stdin_and_with_the_gpu_off_on_intel(self):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp)
        process = mock.Mock(returncode=0, stderr=iter(['whisper_print_progress_callback: progress =  50%\n']))
        process.poll.side_effect = [None, 0]
        open(os.path.join(tmp, 'w.json'), 'w').close()
        seen = []
        with mock.patch.object(subprocess, 'Popen', return_value=process) as popen, \
                mock.patch.object(whisper, 'find_whisper', return_value='whisper-cli'), \
                mock.patch.object(whisper, 'find_model', return_value='m.bin'), \
                mock.patch.object(whisper, 'use_gpu', return_value=False):
            whisper.run_whisper('a.wav', os.path.join(tmp, 'w'), 'fr', progress=seen.append)
        command, options = popen.call_args[0][0], popen.call_args[1]
        self.assertIs(options['stdin'], subprocess.DEVNULL)  # with a terminal as stdin it waited forever
        self.assertIn('-ng', command)
        self.assertEqual(command[command.index('-l') + 1], 'fr')
        self.assertEqual(seen, [50])
