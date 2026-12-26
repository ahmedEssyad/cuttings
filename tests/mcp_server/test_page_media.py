"""download(a page's address): the videos the page holds are found and each is saved."""
import io
import os
from unittest import mock

import pytest

pytest.importorskip('mcp')
pytest.importorskip('PIL')

from cuttings.mcp_server import page_media  # noqa: E402
from cuttings.mcp_server.saving import batch, video_files  # noqa: E402
from tests.support import png_file, SessionTest  # noqa: E402

PAGE = 'https://site.example/'
HTML = ('<title>The product</title><video id="pv" poster="/media/one.jpg"></video>'
        "<script>const srcs = ['/media/one.mp4', '/media/two.mp4'];</script>")


class PageVideosTest(SessionTest):

    def setUp(self):
        super().setUp()
        self.pages = {PAGE: HTML}
        self.asked = []

        def open_url(address, *args, **kwargs):
            self.asked.append(address)
            if address not in self.pages:
                raise IOError('not found')
            reply = io.BytesIO(self.pages[address].encode())
            reply.headers = {}
            return reply
        for patch in (mock.patch.object(self.session.images, 'open_url', side_effect=open_url),
                      mock.patch.object(page_media.safety, 'url_problem', return_value=None),
                      mock.patch.object(page_media, 'has_extractor', side_effect=lambda a: 'tube.example' in a)):
            patch.start()
            self.addCleanup(patch.stop)

    def test_the_videos_of_a_page_become_results(self):
        found, note = page_media.records(PAGE)
        self.assertEqual([r['url'] for r in found], ['https://site.example/media/one.mp4',
                                                     'https://site.example/media/two.mp4'])
        self.assertEqual((found[0]['type'], found[0]['found_on'], found[0]['page_title']),
                         ('video', PAGE, 'The product'))
        self.assertIn('2 videos found (2 on /): %s, %s' % (found[0]['id'], found[1]['id']), note)
        again, _ = page_media.records(PAGE)                  # the same results, not new ones
        self.assertEqual([r['id'] for r in again], [r['id'] for r in found])

    def test_a_video_file_a_picture_and_a_video_site_are_not_read(self):
        for address in ('https://site.example/a.mp4', 'https://site.example/a.jpg', 'https://tube.example/watch/1'):
            self.assertEqual(page_media.records(address), ([], ''))
        self.assertEqual(self.asked, [])

    def test_a_page_without_a_video_says_so(self):
        self.pages['https://site.example/about'] = '<p>Words only.</p>'
        found, note = page_media.records('https://site.example/about')
        self.assertEqual(found, [])
        self.assertIn('no video found', note)

    def test_videos_named_only_in_the_sites_own_scripts(self):
        self.pages['https://site.example/app'] = ('<script src="https://other.example/lib.js"></script>'
                                                  '<script src="/app.js"></script>')
        self.pages['https://site.example/app.js'] = 'load("/films/intro.webm")'
        found, _ = page_media.records('https://site.example/app')
        self.assertEqual([r['url'] for r in found], ['https://site.example/films/intro.webm'])
        self.assertNotIn('https://other.example/lib.js', self.asked)

    def test_videos_in_the_data_the_page_asks_its_site_for(self):
        self.pages['https://site.example/library'] = "<script>load(await api('/api/films'))</script>"
        self.pages['https://site.example/api/films'] = (
            '[{"title": "First film", "poster_url": "/m/1/poster.jpg", "film_url": "/m/1/full.mp4"},'
            ' {"title": "Second film", "film_url": "/m/2/full.mp4"}]')
        found, note = page_media.records('https://site.example/library')
        self.assertEqual([(r['url'], r['title'], r['found_field']) for r in found], [
            ('https://site.example/m/1/full.mp4', 'First film', 'film_url'),
            ('https://site.example/m/2/full.mp4', 'Second film', 'film_url')])
        self.assertEqual(found[0]['thumbnail_url'], 'https://site.example/m/1/poster.jpg')
        self.assertIn('2 on /library', note)

    def test_an_entry_with_several_versions_counts_once_its_largest_file(self):
        self.pages['https://site.example/library'] = "<script>api('/api/films')</script>"
        self.pages['https://site.example/api/films'] = (
            '[{"title": "A film", "loop_url": "/m/1/loop.mp4", "film_url": "/m/1/full.mp4"}]')
        sizes = {'https://site.example/m/1/loop.mp4': 1000, 'https://site.example/m/1/full.mp4': 9000}
        with mock.patch.object(page_media, '_size', side_effect=sizes.get):
            found, note = page_media.records('https://site.example/library')
        self.assertEqual([r['url'] for r in found], ['https://site.example/m/1/full.mp4'])
        self.assertIn('Left out: 1 smaller version of the same videos (loop_url)', note)
        with mock.patch.object(page_media, '_size', return_value=None):       # sizes unknown: both stay
            self.assertEqual(len(page_media.records('https://site.example/library')[0]), 2)

    def test_a_home_address_stands_for_the_site(self):
        self.pages[PAGE] = HTML + ('<a href="/library">Library</a><a href="/library?category=x">X</a>'
                                   '<a href="https://other.example/films">Other</a><a href="/logo.svg">Logo</a>')
        self.pages['https://site.example/library'] = '<video src="/media/three.mp4"></video>'
        found, note = page_media.records(PAGE)
        self.assertEqual([r['url'] for r in found][2:], ['https://site.example/media/three.mp4'])
        self.assertEqual(found[2]['found_on'], 'https://site.example/library')
        self.assertIn('(2 on /, 1 on /library)', note)
        self.assertEqual(self.asked.count('https://site.example/library'), 1)
        self.assertFalse([a for a in self.asked if 'other.example' in a or a.endswith('.svg')])
        self.asked[:] = []
        page_media.records('https://site.example/library')      # a deeper page: that page only
        self.assertEqual(self.asked, ['https://site.example/library'])

    def test_the_pictures_of_a_page_become_results(self):
        self.pages['https://site.example/gallery'] = (
            '<title>Gallery</title><img src="/shots/one.jpg" alt="The first shot"><img src="/render?id=7">'
            '<video src="/media/film.mp4" poster="/media/film.jpg"></video>')
        found, note = page_media.records('https://site.example/gallery', 'pictures')
        self.assertEqual([(r['type'], r['url']) for r in found], [
            ('image', 'https://site.example/shots/one.jpg'), ('image', 'https://site.example/render?id=7'),
            ('image', 'https://site.example/media/film.jpg')])
        self.assertEqual((found[0]['title'], found[0]['page'], found[0]['found_on']),
                         ('The first shot', 'https://site.example/gallery', 'https://site.example/gallery'))
        self.assertIn('3 pictures found (3 on /gallery)', note)
        videos, _ = page_media.records('https://site.example/gallery')
        self.assertEqual([r['url'] for r in videos], ['https://site.example/media/film.mp4'])

    def test_download_saves_the_pictures_of_a_page(self):
        self.pages['https://site.example/gallery'] = '<img src="/shots/one.png"><img src="/shots/two.png">'
        colours = iter(['red', 'blue'])

        def fetch_to_file(url, folder, **kwargs):
            os.makedirs(folder, exist_ok=True)
            return 'success', '', png_file(os.path.join(folder, os.path.basename(url) + '.part'), 64, 48,
                                           next(colours))
        ids = ['https://site.example/gallery']
        with mock.patch.object(self.session.images, 'fetch_to_file', side_effect=fetch_to_file):
            lines = batch.download_items(ids, 720, 500, page='pictures')
        self.assertIn('2 pictures found', lines[0])
        self.assertEqual(len([line for line in lines if ': saved ' in line]), 2, lines)
        self.assertEqual([e['source_url'] for e in self.manifest()], ['https://site.example/shots/one.png',
                                                                      'https://site.example/shots/two.png'])
        self.assertEqual(self.manifest()[0]['page'], 'https://site.example/gallery')

    def test_download_saves_the_documents_of_a_page(self):
        self.pages['https://site.example/guides'] = (
            '<a href="/files/report.pdf">The annual report</a><a href="/files/notes.md">Notes</a>'
            '<a href="/files/gone.pdf">Gone</a><a href="/files/report.pdf">Again</a>')
        self.pages['https://site.example/files/report.pdf'] = '%PDF-1.7 the report'
        self.pages['https://site.example/files/notes.md'] = '# Notes'
        self.pages['https://site.example/files/gone.pdf'] = '<!DOCTYPE html><title>Not found</title>'
        ids = ['https://site.example/guides']
        lines = batch.download_items(ids, 720, 500, page='documents')
        self.assertIn('3 documents found (3 on /guides)', lines[0])
        self.assertTrue(ids[0].startswith('doc-'))
        self.assertIn('something else than a PDF', lines[3])
        entries = self.manifest()
        self.assertEqual([(e['type'], e['format'], os.path.basename(e['file'])) for e in entries],
                         [('document', 'pdf', '1.report.pdf'), ('document', 'md', '2.notes.md')])
        self.assertEqual((entries[0]['source_url'], entries[0]['found_on']),
                         ('https://site.example/files/report.pdf', 'https://site.example/guides'))
        with open(entries[1]['file']) as f:
            self.assertEqual(f.read(), '# Notes')
        self.assertEqual(entries[0]['title'], 'The annual report')
        self.pages['https://site.example/empty'] = '<p>Words.</p>'       # nothing there: not tried as a video
        with mock.patch.object(video_files, 'save_video') as save_video:
            lines = batch.download_items(['https://site.example/empty'], 720, 500, page='documents')
        self.assertIn('no document found', lines[0])
        save_video.assert_not_called()
        again = batch.download_items(['https://site.example/files/report.pdf'], 720, 500)   # by its own address
        self.assertIn('not saved again - already in the project', again[0])
        self.assertEqual(os.listdir(os.path.dirname(entries[0]['file'])).__len__(), 2)        # no leftovers

    def test_download_saves_each_video_of_the_page(self):
        def download_video(self_, url, folder, *args, **kwargs):
            path = os.path.join(folder, '0.%s' % os.path.basename(url))
            with open(path, 'wb') as f:
                f.write(b'video')
            return 'success', '', path
        ids = [PAGE]
        with mock.patch.object(video_files.VideoSearch, 'download_video', download_video), \
                mock.patch.object(video_files.metadata, 'video_meta', return_value={
                    'title': None, 'channel': None, 'license': None, 'platform': None}):
            lines = batch.download_items(ids, 720, 500)
        self.assertIn('2 videos found', lines[0])
        self.assertEqual(len(ids), 2)                         # the page's address gave way to the two ids
        self.assertTrue(all(': saved ' in line for line in lines[1:]), lines)
        entries = self.manifest()
        self.assertEqual([e['source_url'] for e in entries], ['https://site.example/media/one.mp4',
                                                              'https://site.example/media/two.mp4'])
        self.assertEqual(entries[0]['found_on'], PAGE)
