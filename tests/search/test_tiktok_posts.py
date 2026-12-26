"""TikTok videos as read from its pages (no network): accounts, counts, upload times, captions, each video."""

import unittest

from cuttings.search import tiktok_posts


def raw(**changes):
    base = {'link': 'https://www.tiktok.com/@cosmoknowledge/video/7624022133865286925',
            'alt': 'Artemis II has officially launched. #space created by Cosmoknowledge with Cosmoknowledge\'s original sound - Cosmoknowledge',
            'cover': 'https://p19-common-sign.tiktokcdn.com/tos/a~tplv-photomode-zoomcover:720:720.jpeg?x-expires=1',
            'views': '59.3K', 'caption': '', 'user': 'cosmoknowledge', 'pinned': False, 'ad': False}
    base.update(changes)
    return base


class TestTikTok(unittest.TestCase):

    def test_accounts_and_addresses(self):
        for given in ('nasa', '@nasa', 'https://www.tiktok.com/@nasa', 'https://www.tiktok.com/@nasa/video/1'):
            self.assertEqual(tiktok_posts.handle_of(given), 'nasa', given)
        for wrong in ('', 'two words', 'https://www.tiktok.com/explore', 'https://x.com/@nasa'):
            self.assertIsNone(tiktok_posts.handle_of(wrong), wrong)
        self.assertEqual(tiktok_posts.search_url('artemis launch'), 'https://www.tiktok.com/search/video?q=artemis%20launch')
        self.assertEqual(tiktok_posts.timeline_url('nasa'), 'https://www.tiktok.com/@nasa')

    def test_counts(self):
        self.assertEqual(tiktok_posts.number('59.3K'), 59300)
        self.assertEqual(tiktok_posts.number('3M'), 3000000)
        self.assertEqual(tiktok_posts.number('812'), 812)
        self.assertIsNone(tiktok_posts.number(''))

    def test_upload_time_from_the_id(self):
        self.assertEqual(tiktok_posts.posted('7624022133865286925'), '2026-04-02 04:59 UTC')
        self.assertEqual(tiktok_posts.posted('12'), '')
        self.assertEqual(tiktok_posts.posted('x'), '')

    def test_a_video(self):
        post = tiktok_posts.parse(raw())
        self.assertEqual(post['url'], 'https://www.tiktok.com/@cosmoknowledge/video/7624022133865286925')
        self.assertEqual((post['handle'], post['published']), ('@cosmoknowledge', '2026-04-02 04:59 UTC'))
        self.assertEqual(post['text'], 'Artemis II has officially launched. #space')     # TikTok's ending dropped
        self.assertEqual(post['counts'], {'views': 59300})
        self.assertTrue(post['video'] and post['poster'].startswith('https://'))
        self.assertEqual(tiktok_posts.parse(raw(caption='The card’s own  caption'))['text'], 'The card’s own caption')

    def test_photo_posts_pinned_ads_and_non_videos(self):
        photo = tiktok_posts.parse(raw(link='https://www.tiktok.com/@nasa/photo/7681234567890123456', pinned=True))
        self.assertFalse(photo['video'])
        self.assertTrue(photo['photo_post'] and photo['pinned'])
        self.assertTrue(tiktok_posts.parse(raw(ad=True))['ad'])
        self.assertIsNone(tiktok_posts.parse(raw(link='https://www.tiktok.com/@nasa')))
        self.assertIsNone(tiktok_posts.parse({}))
