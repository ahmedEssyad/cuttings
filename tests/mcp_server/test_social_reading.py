"""search_posts / account_posts without the sites: posts become results with their media as results of their own,
ads and protected accounts are left out, the reply lists them, and download takes a post's media."""

import unittest
from unittest import mock

import pytest

pytest.importorskip('mcp')

from mcp.server.mcpserver.exceptions import ToolError  # noqa: E402

from cuttings.mcp_server import accounts_browsers, result_cards, social_reading, state  # noqa: E402
from cuttings.mcp_server.saving import batch  # noqa: E402
from cuttings.mcp_server.tools import posts as post_tools  # noqa: E402
from cuttings.search import x_posts  # noqa: E402
from tests.search.test_x_posts import raw  # noqa: E402


def parsed(**changes):
    return x_posts.parse(raw(**changes))


class TestRecords(unittest.TestCase):

    def setUp(self):
        for patch in (mock.patch.object(result_cards, 'thumbnails', side_effect=lambda records: records),
                      mock.patch.object(result_cards, 'finish', return_value='s-t1'),
                      mock.patch.object(accounts_browsers, 'record', return_value={'handle': '@desk'}),
                      mock.patch.object(accounts_browsers, 'status', return_value={'signed_in': True})):
            patch.start()
            self.addCleanup(patch.stop)

    def test_posts_and_their_media_become_results(self):
        posts = [parsed(), parsed(link='/a/status/2', ad=True), parsed(link='/b/status/3', locked=True),
                 parsed(link='/c/status/4', photos=[], video=True, poster='https://pbs.twimg.com/x.jpg', social='Pinned')]
        shown, every, left = social_reading.records(posts, 'artemis', 10)
        self.assertEqual(left, {'ads': 1, 'protected': 1})
        self.assertEqual([r['type'] for r in every], ['post', 'image', 'post', 'video'])
        first, picture = every[0], every[1]
        self.assertEqual(first['media'], [picture['id']])
        self.assertEqual((picture['page'], picture['post']), (first['url'], first['id']))
        self.assertTrue(picture['url'].endswith('name=orig'))
        video = every[3]
        self.assertEqual((video['url'], video['channel']), ('https://x.com/c/status/4', '@c'))
        self.assertIn('pinned', shown[1]['details'])

    def test_the_limit_counts_usable_posts(self):
        posts = [parsed(link='/a/status/%d' % n) for n in range(1, 6)]
        shown, _, _ = social_reading.records(posts, 'q', 3)
        self.assertEqual(len(shown), 3)

    def test_reply(self):
        with mock.patch.object(social_reading, 'read', return_value=([parsed(text='Long ' * 200 + 'https://go.nasa.gov/4BtnF17')], '')):
            text = social_reading.reply('search_posts', {'query': 'artemis'}, 'https://x.com/search?q=a', 5, 'posts')[0]
        self.assertIn('read signed in as @desk; search s-t1', text)
        self.assertIn('92,666 likes', text)
        self.assertIn('[...]', text)                       # shortened before a word, never through a link
        self.assertNotIn('4Btn', text)
        self.assertIn('media: img-', text)
        with mock.patch.object(social_reading, 'read', return_value=([], 'No results for')):
            self.assertIn('No posts (No results for', social_reading.reply('search_posts', {'query': 'zz'}, 'u', 5, 'posts')[0])


class TestTools(unittest.TestCase):

    def test_what_the_tools_refuse(self):
        with self.assertRaises(ToolError):
            post_tools.search_posts('   ')
        with mock.patch.object(accounts_browsers, 'status', return_value={'signed_in': False}):
            with self.assertRaises(ToolError) as facebook:
                post_tools.search_posts('artemis', site='facebook')
        self.assertIn('sign_in("facebook") first', str(facebook.exception))
        with self.assertRaises(ToolError) as other:
            post_tools.search_posts('artemis', site='myspace')
        self.assertIn('works on: facebook, tiktok, x', str(other.exception))
        with self.assertRaises(ToolError):
            post_tools.account_posts('two words', site='tiktok')
        with self.assertRaises(ToolError):
            post_tools.account_posts('not a handle')

    def test_download_takes_a_posts_media(self):
        post = {'type': 'post', 'url': 'https://x.com/a/status/1', 'media': ['img-z1', 'vid-z1']}
        empty = {'type': 'post', 'url': 'https://x.com/a/status/2', 'media': []}
        with mock.patch.dict(state.session.results, {'post-z1': post, 'post-z2': empty}):
            ids = ['post-z1', 'img-other', 'post-z2']
            batch._posts_opened(ids)
        self.assertEqual(ids, ['img-z1', 'vid-z1', 'img-other', 'post-z2'])


class TestLoggedOutSites(unittest.TestCase):

    def test_tiktok_posts_are_read_logged_out_and_said_so(self):
        from cuttings.search import tiktok_posts
        from tests.search.test_tiktok_posts import raw as tiktok_raw
        video = tiktok_posts.parse(tiktok_raw())
        with mock.patch.object(social_reading, 'read', return_value=([video], '')), \
                mock.patch.object(result_cards, 'thumbnails', side_effect=lambda records: records), \
                mock.patch.object(result_cards, 'finish', return_value='s-t2'), \
                mock.patch.object(accounts_browsers, 'status', return_value={'signed_in': False}):
            text = social_reading.reply('search_posts', {'query': 'artemis'}, 'u', 5, 'posts', 'tiktok')[0]
        self.assertIn('read logged out', text)
        self.assertIn('59,300 views', text)
        self.assertIn('media: vid-', text)
