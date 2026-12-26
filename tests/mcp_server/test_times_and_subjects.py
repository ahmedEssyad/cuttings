"""Frame times, sizes, captions and the subject of a script."""

import os
import unittest

import pytest

pytest.importorskip('mcp')

from cuttings.mcp_server import formatting, profiles  # noqa: E402
from cuttings.mcp_server.saving import video_files  # noqa: E402
from cuttings.mcp_server.tools import coverage  # noqa: E402
from cuttings.media import detection, sizes  # noqa: E402
from cuttings.research import claim_checks  # noqa: E402
from tests.support import SessionTest  # noqa: E402


class TestTimesAndSizes(SessionTest):

    def test_tenths(self):
        self.assertEqual(formatting.clock_tenths(120.4), '2:00.4')
        self.assertEqual(formatting.clock_tenths(59.96), '1:00.0')
        self.assertEqual(formatting.clock_tenths(3725.25), '1:02:05.2')

    def test_a_size_the_site_does_not_deliver_is_not_advised(self):
        self.assertEqual(video_files.best_offered({'best_resolution': 2160}), 2160)
        self.assertEqual(video_files.best_offered({'best_resolution': 2160, 'largest_fetched': 1080}), 1080)
        self.assertIn('already at the largest size', sizes.size_warning(1080, 1920, (9, 16), '2160x3840',
                                                                             have=1080, best=1080))

    def test_the_newest_copy_of_a_video_is_the_project_one(self):
        folder = self.session.project_dir('videos')
        old, new = os.path.join(folder, '1.a.mp4'), os.path.join(folder, '2.a.mp4')
        for path in (old, new):
            open(path, 'w').close()
        url = 'https://www.youtube.com/watch?v=abcdefghijk'
        self.session.change_manifest(lambda e: [{'type': 'video', 'file': old, 'source_url': url, 'replaced_by': new},
                                                {'type': 'video', 'file': new, 'source_url': url}])
        self.assertEqual(video_files._video_in_project('test', url)['file'], new)


class TestCaptionsNotBackdrops(unittest.TestCase):

    def test_only_lower_captions_are_avoided(self):
        backdrop = (0.2, 0.05, 0.6, 0.08)     # "European Parliament" behind the speaker
        name_bar = (0.05, 0.78, 0.4, 0.06)    # a lower-third name label
        subtitle = (0.15, 0.88, 0.7, 0.05)
        kept, left = detection.overlay_text([[backdrop, name_bar, subtitle], [backdrop]])
        self.assertEqual(kept, [[name_bar, subtitle], []])
        self.assertEqual(left, 2)


class TestSubjectArgument(SessionTest):

    def test_subject_given_holds_even_when_a_line_points_elsewhere(self):
        profiles.save_profile({'entities': [{'name': 'Intel', 'aliases': []}, {'name': 'AMD', 'aliases': []}]})
        text = coverage.coverage(script='Chip stocks fell too.', subject='Intel')
        self.assertIn('about: Intel (subject=Intel)', text)

    def test_claims_of_the_subject_come_first(self):
        a = {'entity': 'Intel', 'definition': 'value', 'value': 13.7e9, 'unit': 'USD', 'as_of': 'Q3', 'source': 'Intel'}
        b = {'entity': 'AMD', 'definition': 'value', 'value': 13.7e9, 'unit': 'USD', 'as_of': 'Q3', 'source': 'AMD'}
        result = claim_checks.check_text('Revenue reached $13.7 billion.', [b, a], ['Intel'])
        self.assertIn('Intel', result[0][1])
