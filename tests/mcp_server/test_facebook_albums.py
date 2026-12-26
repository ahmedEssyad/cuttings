"""Every photo of a Facebook post or album through the viewer, without Facebook: the walk reaches both ends in
the set's order, steps are counted as steps, a post's single photo stays one photo, and download takes them."""

import unittest
from unittest import mock

import pytest

pytest.importorskip('mcp')

from mcp.server.mcpserver.exceptions import ToolError  # noqa: E402

from cuttings.mcp_server import accounts_browsers, facebook_albums, privacy, result_store  # noqa: E402
from cuttings.mcp_server.saving import batch  # noqa: E402
from cuttings.search import facebook_photos  # noqa: E402

PHOTO = 'https://www.facebook.com/photo/?fbid=%d&set=%s'


class Viewer(object):
    """Facebook's photo viewer over photos 1..n of one set: next / previous stop at the ends."""

    def __init__(self, count=6, set_name='a.105', grid_first=3, links=None, loops=False):
        self.set, self.count, self.at, self.loops = set_name, count, None, loops
        self.links = links if links is not None else [{'href': PHOTO % (grid_first, set_name), 'text': ''}]
        self.steps, self.pages = 0, 0

    def view(self):
        if self.at is None:
            return {'page': 'https://www.facebook.com/media/set/', 'src': '', 'video': False}
        return {'page': PHOTO % (self.at, self.set), 'src': 'https://scontent.x/%d.jpg?cstp=mx2048x1365' % self.at,
                'width': 900, 'height': 600, 'video': False, 'title': '(2) Facebook', 'author': 'Desk',
                'when': '12 January 2017', 'caption': 'Photo %d of the launch' % self.at}

    def execute_script(self, script, *args):
        if script == facebook_photos.LINKS_JS:
            return {'links': self.links, 'title': '(2) Launch day | Facebook', 'text': ''}
        if script == facebook_photos.VIEW_JS:
            return self.view()
        if script == facebook_photos.STEP_JS:
            if self.loops:                          # a post's viewer: round and round
                self.at = self.at % self.count + 1 if args[0] else (self.at - 2) % self.count + 1
            else:
                self.at = min(self.count, self.at + 1) if args[0] else max(1, self.at - 1)
            return True
        if 'a.href === want' in script:
            self.at = int(facebook_photos.fbid_of(args[0]))
            return True
        raise AssertionError(script[:40])

    def get(self, url):
        self.pages += 1
        self.at = int(facebook_photos.fbid_of(url)) if facebook_photos.fbid_of(url) else None

    def stepped(self):
        self.steps += 1


def reading(viewer):
    def read_page(key, url, read, tool=None):
        viewer.get(url)
        return read(viewer)
    return mock.patch.object(accounts_browsers, 'read_page', side_effect=read_page)


class TestWalk(unittest.TestCase):

    def setUp(self):
        patch = mock.patch.object(facebook_albums, 'STEP_WAIT', 0.01)
        patch.start()
        self.addCleanup(patch.stop)

    def test_an_album_is_walked_to_both_ends_in_its_order(self):
        viewer = Viewer(grid_first=3)
        with reading(viewer):
            found = facebook_albums.read('https://www.facebook.com/media/set/?set=a.105&type=3')
        self.assertEqual([facebook_photos.fbid_of(v['page']) for v in found['views']], ['1', '2', '3', '4', '5', '6'])
        self.assertEqual(viewer.pages, 2)           # the album, then back at its first photo once
        self.assertGreaterEqual(viewer.steps, 6)

    def test_a_post_walks_its_own_set(self):
        links = [{'href': PHOTO % (9, 'a.1'), 'text': ''}, {'href': PHOTO % (1, 'pcb.50'), 'text': ''},
                 {'href': PHOTO % (4, 'pcb.50'), 'text': '+2'}]
        viewer = Viewer(count=5, set_name='pcb.50', links=links, loops=True)
        with reading(viewer):
            found = facebook_albums.read('https://www.facebook.com/desk/posts/pfbid0')
        self.assertEqual([facebook_photos.fbid_of(v['page']) for v in found['views']], ['1', '2', '3', '4', '5'])
        self.assertEqual(viewer.pages, 1)           # came round: no walk back
        self.assertEqual((found['shown_more'], found['expected']), (2, 3))

    def test_a_post_with_one_photo_of_an_album_is_that_photo_only(self):
        viewer = Viewer(count=40, set_name='a.1', links=[{'href': PHOTO % (7, 'a.1'), 'text': ''}])
        with reading(viewer):
            found = facebook_albums.read('https://www.facebook.com/desk/posts/pfbid0')
        self.assertEqual([facebook_photos.fbid_of(v['page']) for v in found['views']], ['7'])

    def test_a_post_without_photos(self):
        viewer = Viewer(links=[])
        with reading(viewer), mock.patch.object(facebook_albums, 'LOAD_WAIT', 0.01):
            self.assertEqual(facebook_albums.read('https://www.facebook.com/desk/posts/pfbid0')['views'], [])


class TestRecords(unittest.TestCase):

    def test_each_photo_is_a_picture_result(self):
        viewer = Viewer(count=3, grid_first=1)
        with reading(viewer), mock.patch.object(result_store, 'keep'), \
                mock.patch.object(privacy, 'record_flags', return_value=None):
            made, note = facebook_albums.records('https://www.facebook.com/media/set/?set=a.105&type=3')
        self.assertEqual(len(made), 3)
        first = made[0]
        self.assertEqual((first['type'], first['width'], first['height']), ('image', 2048, 1365))
        self.assertEqual(first['page'], PHOTO % (1, 'a.105'))
        self.assertEqual((first['author'], first['published'], first['title']), ('Desk', '12 January 2017', 'Photo 1 of the launch'))
        self.assertEqual(first['details'], 'photo 1 of 3')
        self.assertIn('3 photos found', note)

    def test_fewer_than_the_post_says_is_said(self):
        viewer = Viewer(set_name='pcb.5')
        viewer.at = 1
        found = {'title': '', 'text': 'Launch', 'views': [viewer.view()], 'shown_more': 2, 'expected': 6}
        with mock.patch.object(facebook_albums, 'read', return_value=found), mock.patch.object(result_store, 'keep'), \
                mock.patch.object(privacy, 'record_flags', return_value=None):
            made, note = facebook_albums.records('https://www.facebook.com/desk/posts/pfbid0')
        self.assertIn('holds 6: 1 were reached', note)

    def test_other_addresses_are_not_read(self):
        with mock.patch.object(facebook_albums, 'read') as read:
            self.assertEqual(facebook_albums.records('https://www.facebook.com/reel/12'), ([], ''))
        read.assert_not_called()


class TestDownload(unittest.TestCase):

    def test_an_album_address_becomes_its_photos(self):
        album = 'https://www.facebook.com/media/set/?set=a.105&type=3'
        made = [{'id': 'img-f1'}, {'id': 'img-f2'}]
        with mock.patch.object(facebook_albums, 'records', return_value=(made, 'two found')):
            ids = ['img-a', album]
            notes, nothing = batch._facebook_opened(ids)
        self.assertEqual(ids, ['img-a', 'img-f1', 'img-f2'])
        self.assertEqual((notes, nothing), (['two found'], {}))

    def test_an_address_not_read_is_said_and_not_tried_as_a_page(self):
        post = 'https://www.facebook.com/desk/posts/pfbid0'
        with mock.patch.object(facebook_albums, 'records', side_effect=ToolError('The tool is not signed in')):
            notes, nothing = batch._facebook_opened([post])
        self.assertIn('not signed in', nothing[post])
        with mock.patch.object(batch.page_media, 'records') as pages:
            batch._pages_opened([post], skip=nothing)
        pages.assert_not_called()


class TestPageAlbums(unittest.TestCase):

    def test_album_names_and_counts(self):
        from cuttings.mcp_server import facebook_pages
        self.assertEqual(facebook_pages.album_name('Photos de couverture\n315 éléments'), ('Photos de couverture', 315))
        self.assertEqual(facebook_pages.album_name('Launch day\n1\u202f234 items'), ('Launch day', 1234))
        self.assertEqual(facebook_pages.album_name('Launch day'), ('Launch day', None))

    def test_a_page_lists_its_albums_as_results_to_download_whole(self):
        from cuttings.mcp_server import facebook_pages, result_cards
        found = {'title': '(2) NASA | Facebook', 'albums': [
            {'set': 'a.1', 'text': 'Campout\n4 items', 'cover': 'https://scontent.x/c.jpg'}]}
        with mock.patch.object(facebook_pages, 'read', return_value=found), \
                mock.patch.object(facebook_pages, 'recent', return_value=['2 recent posts of NASA ...']) as recent, \
                mock.patch.object(result_cards, 'thumbnails'), mock.patch.object(result_cards, 'finish', return_value='s-t3'), \
                mock.patch.object(privacy, 'record_flags', return_value=None):
            reply = facebook_pages.reply('NASA', 5)
        self.assertEqual(reply[0], '2 recent posts of NASA ...')     # its recent posts first, from a search for its name
        recent.assert_called_once_with('NASA', 'NASA', 5)
        text = reply[1]
        self.assertIn('Campout · album of 4 photos', text)
        self.assertIn('https://www.facebook.com/media/set/?set=a.1&type=3', text)
        post = 'post-' + text.split('post-')[1].split()[0]
        with mock.patch.object(batch, '_known', return_value={'type': 'post', 'url': 'https://www.facebook.com/media/set/?set=a.1&type=3', 'media': []}):
            ids = [post]
            batch._posts_opened(ids)
        self.assertEqual(ids, ['https://www.facebook.com/media/set/?set=a.1&type=3'])


class TestSteps(unittest.TestCase):

    def test_facebook_counts_viewer_steps_apart_from_pages(self):
        lane = accounts_browsers.lane_of('facebook')
        self.assertEqual(lane.steps_per_hour, 300)
        self.assertIn('CUTTINGS_FACEBOOK_STEPS_PER_HOUR', lane.steps_reason())
        self.assertIsNone(accounts_browsers.lane_of('x').steps_per_hour)


if __name__ == '__main__':
    unittest.main()
