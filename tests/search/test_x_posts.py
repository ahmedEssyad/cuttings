"""Posts on X as read from the page (no network): accounts, addresses, counts, picture sizes, and each post."""

import unittest

from cuttings.search import x_posts


def raw(**changes):
    base = {'link': '/NASA/status/2130037478379663637', 'time': '2026-12-07T20:31:05.000Z', 'name': 'NASA\n@NASA\n·\n2d',
            'text': 'Seven images. Dive in: https://nasa.gov/RomanFirstImages/…', 'social': '',
            'photos': ['https://pbs.twimg.com/media/HY9oPZj?format=jpg&name=small',
                       'https://abs.twimg.com/emoji/v2/svg/1f680.svg'],
            'video': False, 'poster': '', 'locked': False, 'quoted': False, 'ad': False, 'cut': False,
            'replies': '1,795 Replies. Reply', 'reposts': '22,978 reposts. Repost', 'likes': '92,666 Likes. Like',
            'views': '7946105 views. View post analytics'}
    base.update(changes)
    return base


class TestAddresses(unittest.TestCase):

    def test_accounts(self):
        for given in ('NASA', '@NASA', 'https://x.com/NASA', 'https://twitter.com/NASA/status/1', 'https://mobile.x.com/NASA/'):
            self.assertEqual(x_posts.handle_of(given), 'NASA', given)
        for wrong in ('', 'two words', 'https://example.com/NASA', '@toolonghandle1234', 'home', 'https://x.com/search?q=a'):
            self.assertIsNone(x_posts.handle_of(wrong), wrong)

    def test_search_and_timeline_addresses(self):
        self.assertEqual(x_posts.search_url('from:NASA "short stack"'),
                         'https://x.com/search?q=from%3ANASA%20%22short%20stack%22&src=typed_query&f=live')
        self.assertNotIn('f=live', x_posts.search_url('artemis', latest=False))
        self.assertEqual(x_posts.timeline_url('NASA', replies=True), 'https://x.com/NASA/with_replies')


class TestValues(unittest.TestCase):

    def test_counts_from_button_labels(self):
        self.assertEqual(x_posts.number('92,666 Likes. Like'), 92666)
        self.assertEqual(x_posts.number('7946105 views. View post analytics'), 7946105)
        self.assertEqual(x_posts.number('Like'), 0)            # nobody yet
        self.assertIsNone(x_posts.number(''))

    def test_pictures_at_full_size(self):
        self.assertEqual(x_posts.original('https://pbs.twimg.com/media/A?format=jpg&name=small'),
                         'https://pbs.twimg.com/media/A?format=jpg&name=orig')
        self.assertEqual(x_posts.original('https://pbs.twimg.com/media/A.jpg'), 'https://pbs.twimg.com/media/A.jpg?name=orig')
        self.assertEqual(x_posts.picture_format('https://pbs.twimg.com/media/A?format=png&name=orig'), 'png')

    def test_times_and_text(self):
        self.assertEqual(x_posts.when('2026-12-07T20:31:05.000Z'), '2026-12-07 20:31 UTC')
        self.assertEqual(x_posts.when(''), '')
        self.assertEqual(x_posts.clean_text(' See https://nasa.gov/Roman/… now '), 'See https://nasa.gov/Roman/ now')


class TestPosts(unittest.TestCase):

    def test_a_post(self):
        post = x_posts.parse(raw())
        self.assertEqual(post['url'], 'https://x.com/NASA/status/2130037478379663637')
        self.assertEqual((post['handle'], post['author'], post['published']), ('@NASA', 'NASA', '2026-12-07 20:31 UTC'))
        self.assertEqual(post['text'], 'Seven images. Dive in: https://nasa.gov/RomanFirstImages/')
        self.assertEqual(post['photos'], ['https://pbs.twimg.com/media/HY9oPZj?format=jpg&name=orig'])  # no emoji
        self.assertEqual(post['counts'], {'replies': 1795, 'reposts': 22978, 'likes': 92666, 'views': 7946105})
        self.assertFalse(post['pinned'] or post['protected'] or post['ad'] or post['repost_by'])

    def test_what_a_post_is_marked_with(self):
        self.assertEqual(x_posts.parse(raw(social='NASA Artemis reposted'))['repost_by'], 'NASA Artemis')
        self.assertTrue(x_posts.parse(raw(social='Pinned'))['pinned'])
        self.assertTrue(x_posts.parse(raw(locked=True))['protected'])
        self.assertTrue(x_posts.parse(raw(ad=True))['ad'])
        self.assertTrue(x_posts.parse(raw(quoted=True))['quotes_a_post'])
        self.assertTrue(x_posts.parse(raw(cut=True))['text_cut'])
        self.assertTrue(x_posts.parse(raw(video=True, poster='https://pbs.twimg.com/amplify_video_thumb/1/img/a.jpg'))['video'])

    def test_not_a_post(self):
        self.assertIsNone(x_posts.parse(raw(link='')))
        self.assertIsNone(x_posts.parse(raw(link='/NASA/photo/1')))
        self.assertIsNone(x_posts.parse({}))
