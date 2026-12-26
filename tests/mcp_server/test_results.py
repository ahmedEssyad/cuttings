"""Duplicate results and link lookups through the server."""

import unittest
from unittest import mock

import pytest

from cuttings.search import google_links


class ToolTests(unittest.TestCase):

    def setUp(self):
        pytest.importorskip('mcp')
        from cuttings.mcp_server import jobs
        from cuttings.mcp_server import links
        from cuttings.mcp_server import safety
        self.jobs, self.links, self.safety = jobs, links, safety

    def test_same_clip_on_several_sites_is_one_row(self):
        rows = [{'title': 'Anthropic made its debut as a public company today', 'url': 'https://www.google.com/goto?url=1', 'site': 'Instagram'},
                {'title': 'Anthropic made its debut as a public company today', 'url': 'https://www.facebook.com/reel/9', 'site': 'Facebook'},
                {'title': 'Anthropic made its debut as a public company today!', 'url': 'https://www.tiktok.com/@b/video/1', 'site': 'TikTok'},
                {'title': 'Market update', 'url': 'https://www.youtube.com/watch?v=aaa', 'site': 'YouTube'},
                {'title': 'Market update', 'url': 'https://www.youtube.com/watch?v=bbb', 'site': 'YouTube'},  # another video
                {'title': 'Market update', 'url': 'https://www.youtube.com/watch?v=aaa', 'site': 'YouTube'}]  # the same
        merged = self.links.merge_duplicates(rows)
        self.assertEqual([(r['site'], r['url'], r['also_on']) for r in merged],
                         [('Facebook', 'https://www.facebook.com/reel/9', ['Instagram', 'TikTok']),
                          ('YouTube', 'https://www.youtube.com/watch?v=aaa', []),
                          ('YouTube', 'https://www.youtube.com/watch?v=bbb', [])])

    def test_lookup_job_fills_addresses_and_stops_when_google_asks_too_long(self):
        records = [{'id': 'news-1', 'type': 'news', 'link': 'https://www.google.com/goto?url=1'},
                   {'id': 'vid-2', 'type': 'video', 'url': 'https://www.google.com/goto?url=2'},
                   {'id': 'news-3', 'type': 'news', 'link': 'https://www.google.com/goto?url=3'},
                   {'id': 'news-4', 'type': 'news', 'link': 'https://www.google.com/goto?url=4'}]
        answers = {'1': ('https://www.reuters.com/a', 3), '2': ('https://www.instagram.com/reel/x/', 5),
                   '3': ('https://www.google.com/goto?url=3', 0)}
        job = self.jobs.Job([r['id'] for r in records], 'test')
        with mock.patch.object(google_links, 'resolve_patiently', side_effect=lambda link, *a: answers[link[-1]]), \
                mock.patch.object(self.safety, 'url_problem', return_value=None):
            self.links._resolve_job(job, records)
        self.assertEqual(records[0]['link'], 'https://www.reuters.com/a')
        self.assertEqual(records[1]['url'], 'https://www.instagram.com/reel/x/')
        self.assertEqual(job.lines[:2], ['news-1: https://www.reuters.com/a', 'vid-2: https://www.instagram.com/reel/x/'])
        self.assertIn('Not looked up: news-3, news-4', job.lines[2])   # stopped instead of waiting longer and longer
        self.assertIn('looks them up then', job.lines[2])
