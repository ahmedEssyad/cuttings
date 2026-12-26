"""Facebook posts as its search shows them (no network): the post's address from its photos, the photo count
with the last tile's "+N", pages' addresses without tracking, handles."""

import unittest

from cuttings.search import facebook_photos, facebook_posts as fb

SEARCH = 'https://www.facebook.com/search/posts/?__cft__[0]=AZgK&__tn__=%2CO'


def raw(**changes):
    found = {'author': 'NASA - National Aeronautics and Space Administration',
             'author_href': 'https://www.facebook.com/NASA?__cft__[0]=AZgK',
             'text': 'Liftoff.', 'more': True, 'photo_links': [], 'thumbs': [], 'plus': '',
             'when': 'Mercredi 1 avril 2026 à 22:44', 'date_href': SEARCH, 'video': False, 'video_link': '',
             'poster': '', 'ad': False}
    found.update(changes)
    return found


class TestParse(unittest.TestCase):

    def test_a_post_with_photos_is_reached_through_their_set(self):
        links = ['https://www.facebook.com/photo/?fbid=%d&set=pcb.1426350639672300&__cft__[0]=x' % n for n in (1, 2, 3, 4)]
        post = fb.parse(raw(photo_links=links, thumbs=['t1', 't2', 't3', 't4'], plus='+3'))
        self.assertEqual(post['url'], 'https://www.facebook.com/1426350639672300')
        self.assertEqual(facebook_photos.kind(post['url']), 'post')
        self.assertEqual((post['photo_count'], post['photos'], post['thumbs']), (6, [], ['t1']))
        self.assertEqual((post['handle'], post['published'], post['text_cut']), ('@NASA', 'Mercredi 1 avril 2026 à 22:44', True))

    def test_one_photo_is_its_own_page(self):
        post = fb.parse(raw(photo_links=['https://www.facebook.com/photo/?fbid=7&set=a.4166&__cft__[0]=x']))
        self.assertEqual(post['url'], 'https://www.facebook.com/photo/?fbid=7&set=a.4166')
        self.assertEqual(post['photo_count'], 1)

    def test_a_post_the_search_gives_no_address_for(self):
        post = fb.parse(raw(video=True))
        self.assertFalse(post['has_address'])
        self.assertEqual(post['url'], 'https://www.facebook.com/NASA')       # its author's page
        self.assertTrue(post['video_unreached'])
        self.assertFalse(post['video'])
        self.assertNotEqual(post['key'], fb.parse(raw(text='Run it back!'))['key'])

    def test_a_timeline_date_link_is_the_post(self):
        post = fb.parse(raw(date_href='https://www.facebook.com/NASA/posts/pfbid0Vp9?__cft__[0]=x'))
        self.assertEqual(post['url'], 'https://www.facebook.com/NASA/posts/pfbid0Vp9')

    def test_a_video_link(self):
        post = fb.parse(raw(video=True, video_link='https://www.facebook.com/NASA/videos/123/?__cft__[0]=x'))
        self.assertEqual((post['url'], post['video']), ('https://www.facebook.com/NASA/videos/123/', True))

    def test_not_a_post(self):
        self.assertIsNone(fb.parse(raw(author='', text='')))

    def test_a_search_is_not_a_post(self):
        self.assertIsNone(facebook_photos.kind(SEARCH))


class TestAddresses(unittest.TestCase):

    def test_handles(self):
        for given in ('NASA', '@NASA', 'facebook.com/NASA', 'https://www.facebook.com/NASA/photos_albums'):
            self.assertEqual(fb.handle_of(given), 'NASA', given)
        for given in ('', 'not a page!', 'https://www.facebook.com/search/posts/?q=x', 'groups'):
            self.assertIsNone(fb.handle_of(given), given)

    def test_urls(self):
        self.assertEqual(fb.search_url('artemis launch'), 'https://www.facebook.com/search/posts/?q=artemis%20launch')
        self.assertEqual(fb.timeline_url('NASA'), 'https://www.facebook.com/NASA')


if __name__ == '__main__':
    unittest.main()
