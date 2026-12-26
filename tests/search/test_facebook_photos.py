"""Facebook addresses that hold photos, and what the viewer's address and pictures say (no network)."""

import unittest

from cuttings.search import facebook_photos as fp


class TestAddresses(unittest.TestCase):

    def test_kinds(self):
        self.assertEqual(fp.kind('https://www.facebook.com/media/set/?set=a.105&type=3'), 'album')
        self.assertEqual(fp.kind('https://www.facebook.com/photo/?fbid=17&set=pcb.18'), 'photo')
        self.assertEqual(fp.kind('https://www.facebook.com/photo.php?fbid=17'), 'photo')
        self.assertEqual(fp.kind('https://www.facebook.com/NASA/photos/a.105/17/'), 'photo')
        self.assertEqual(fp.kind('https://www.facebook.com/NASA/posts/pfbid0Vp9'), 'post')
        self.assertEqual(fp.kind('https://www.facebook.com/permalink.php?story_fbid=1&id=2'), 'post')
        self.assertEqual(fp.kind('https://www.facebook.com/share/p/1AbCdE/'), 'post')
        self.assertEqual(fp.kind('https://m.facebook.com/groups/club/permalink/55/'), 'post')
        for other in ('https://www.facebook.com/watch?v=1', 'https://www.facebook.com/reel/12',
                      'https://www.facebook.com/NASA/videos/12', 'https://www.facebook.com/NASA',
                      'https://x.com/a/posts/1', 'https://notfacebook.com/media/set/?set=a.1'):
            self.assertIsNone(fp.kind(other), other)

    def test_set_and_photo_ids(self):
        self.assertEqual(fp.set_of('https://www.facebook.com/photo/?fbid=17&set=pcb.18&__cft__[0]=x'), 'pcb.18')
        self.assertEqual(fp.set_of('https://www.facebook.com/NASA/photos/a.105/17/'), 'a.105')
        self.assertEqual(fp.fbid_of('https://www.facebook.com/NASA/photos/a.105/17/'), '17')
        self.assertEqual(fp.fbid_of('https://www.facebook.com/photo/?fbid=17&set=a.1'), '17')
        self.assertEqual(fp.set_of('https://www.facebook.com/photo.php?fbid=17'), '')

    def test_full_size_from_the_address(self):
        self.assertEqual(fp.full_size('https://scontent.x/v/1_n.jpg?stp=dst-jpg_tt6&cstp=mx2048x1363&ctp=s552'),
                         (2048, 1363))
        self.assertIsNone(fp.full_size('https://scontent.x/v/1_n.jpg'))


class TestPostPage(unittest.TestCase):

    def links(self):
        return [{'href': 'https://www.facebook.com/photo/?fbid=9&set=a.105', 'text': ''},       # another photo
                {'href': 'https://www.facebook.com/photo/?fbid=1&set=pcb.50', 'text': ''},
                {'href': 'https://www.facebook.com/photo/?fbid=2&set=pcb.50', 'text': '+16'}]

    def test_the_post_set_is_opened_first(self):
        self.assertEqual(fp.start_of(self.links()), 'https://www.facebook.com/photo/?fbid=1&set=pcb.50')
        self.assertEqual(fp.start_of(self.links(), 'a.105'), 'https://www.facebook.com/photo/?fbid=9&set=a.105')
        self.assertIsNone(fp.start_of([]))

    def test_more_than_shown(self):
        self.assertEqual(fp.more_than_shown(self.links()), 16)
        self.assertEqual(fp.more_than_shown(self.links()[:2]), 0)

    def test_clean_title(self):
        self.assertEqual(fp.clean_title('(2) Seven... - NASA | Facebook'), 'Seven... - NASA')
        self.assertEqual(fp.clean_title('(2) Facebook'), 'Facebook')


if __name__ == '__main__':
    unittest.main()
