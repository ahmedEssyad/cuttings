"""Pace targets and source tags."""

import os
import unittest

import pytest

from mcp.server.mcpserver.exceptions import ToolError

pytest.importorskip('mcp')

from cuttings.mcp_server import metadata, pacing, profiles, state  # noqa: E402
from cuttings.mcp_server.tools import profile  # noqa: E402
from tests.support import SessionTest  # noqa: E402


class TestPace(SessionTest):

    def test_shots_per_minute_sets_the_pace_and_the_gap(self):
        profile.profile(action='set', shots_per_minute=75)
        settings = profiles.read_profile()
        self.assertAlmostEqual(pacing._shot_seconds(settings), 0.8)
        items = [{'text': ' '.join(['word'] * 25)}, {'text': ' '.join(['word'] * 15)}]   # 16 s spoken
        lines, need, have = pacing.pace_report(items, settings, entries=[])
        self.assertEqual(need, 13 + 8)
        self.assertEqual(have, 0)
        self.assertIn('21 short of the pace', lines[1])
        self.assertIn('no long video in the project yet', lines[2])
        # shot_seconds given later wins over the pace
        profile.profile(action='set', shot_seconds=2.0)
        self.assertEqual(pacing._shot_seconds(profiles.read_profile()), 2.0)

    def test_long_videos_are_named_for_short_pieces(self):
        folder = state.session.project_dir('videos')
        path = os.path.join(folder, '1.launch.mp4')
        open(path, 'wb').close()
        entries = [{'type': 'video', 'file': path, 'duration_seconds': 300}]
        profile.profile(action='set', shots_per_minute=75)
        lines, need, have = pacing.pace_report([{'text': ' '.join(['w'] * 50)}], profiles.read_profile(), entries)
        self.assertEqual(have, 1)
        self.assertIn('harvest_moments(<video>, short=24, cut=True)', lines[2])
        self.assertIn('1.launch.mp4', lines[2])
        with self.assertRaises(ToolError):
            profile.profile(action='set', shots_per_minute=0)


class TestSourceTag(unittest.TestCase):

    def test_outlet_date_author_and_what_is_missing(self):
        fields = metadata.source_fields({'site': '', 'publisher': 'Met Office', 'published': '2026-11-20',
                                            'author': ''}, 'https://www.metoffice.gov.uk/news/a')
        self.assertEqual(fields['source_tag'], 'Met Office · 20 Nov 2026')
        self.assertEqual(fields['missing'], ['author'])
        fields = metadata.source_fields({}, 'https://www.example.org/a')
        self.assertEqual(fields['outlet'], 'example.org')
        self.assertEqual(fields['missing'], ['date', 'author'])
        self.assertIn('date not found on the page', metadata.source_line(fields))

    def test_tidy_line(self):
        self.assertEqual(metadata.tidy_line({}), '')
        text = metadata.tidy_line({'hidden': 3, 'labels': ['Advertisement'], 'crossing': 0})
        self.assertIn('hid 3 bits of page clutter in the crop ("Advertisement")', text)
