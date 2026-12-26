"""The videos a page holds, read from its code."""
import unittest

from cuttings.capture import embedded_videos

BASE = 'https://site.example/product/'


class EmbeddedVideosTest(unittest.TestCase):

    def urls(self, html):
        return [v['url'] for v in embedded_videos.found(html, BASE)]

    def test_video_and_source_tags(self):
        html = ('<video poster="/p.jpg" title="The demo"><source src="/media/a.webm" type="video/webm">'
                '<source data-src="a.mp4"></video><video src="blob:https://site.example/1"></video>')
        found = embedded_videos.found(html, BASE)
        self.assertEqual([v['url'] for v in found],
                         ['https://site.example/media/a.webm', 'https://site.example/product/a.mp4'])
        self.assertEqual((found[0]['how'], found[0]['poster'], found[0]['title']),
                         ('tag', 'https://site.example/p.jpg', 'The demo'))

    def test_a_video_set_by_the_page_script(self):
        html = ('<video id="pv" muted poster="/media/one.jpg"></video><script>'
                "const srcs = ['/media/one.mp4', '/media/two.mp4']; pv.src = srcs[0];"
                'const name = "notes.txt", raw = `clip`;</script>')
        found = embedded_videos.found(html, BASE)
        self.assertEqual([v['url'] for v in found],
                         ['https://site.example/media/one.mp4', 'https://site.example/media/two.mp4'])
        self.assertEqual(found[0]['how'], 'script')

    def test_words_that_only_look_like_a_file_are_left(self):
        self.assertEqual(self.urls('<p>Drop my-raw-clip.mp4 here</p><i>out/AE-07.mp4</i>'), [])
        self.assertEqual(self.urls('<script>x = "clip.mp4"</script>'), [])       # a bare name, no path

    def test_players_of_video_sites_and_page_fields(self):
        html = ('<iframe src="https://www.youtube.com/embed/abcdefghijk" title="Talk"></iframe>'
                '<iframe src="https://ads.example/frame"></iframe>'
                '<meta property="og:video" content="https://cdn.example/v/film.mp4?x=1&amp;y=2">'
                '<meta property="og:video:url" content="https://site.example/watch">'
                '<script type="application/ld+json">{"@graph": [{"@type": "VideoObject", "name": "Launch",'
                ' "contentUrl": "https://cdn.example/v/launch.m3u8", "thumbnailUrl": ["https://cdn.example/t.jpg"]}]}'
                '</script>')
        found = embedded_videos.found(html, BASE)
        self.assertEqual([(v['url'], v['how']) for v in found], [
            ('https://www.youtube.com/embed/abcdefghijk', 'player'),
            ('https://cdn.example/v/film.mp4?x=1&y=2', 'page field'),
            ('https://cdn.example/v/launch.m3u8', 'page field')])
        self.assertEqual((found[2]['title'], found[2]['poster']), ('Launch', 'https://cdn.example/t.jpg'))

    def test_each_address_once_and_a_limit(self):
        html = '<video src="/a.mp4"></video><script>s = "/a.mp4"</script>' + ''.join(
            '<video src="/v%d.mp4"></video>' % n for n in range(embedded_videos.MOST + 30))
        urls = self.urls(html)
        self.assertEqual(len(urls), embedded_videos.MOST)
        self.assertEqual(urls.count('https://site.example/a.mp4'), 1)

    def test_files_and_titles(self):
        self.assertTrue(embedded_videos.is_file('https://a.example/x.MP4?t=1'))
        self.assertFalse(embedded_videos.is_file('https://a.example/mp4/page'))
        self.assertEqual(embedded_videos.page_title('<title> A &amp; B\n page </title>'), 'A & B page')
