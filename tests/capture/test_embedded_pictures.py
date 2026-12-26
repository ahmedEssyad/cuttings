"""The pictures a page holds, read from its code."""
import unittest

from cuttings.capture import embedded_pictures

BASE = 'https://site.example/product/'


class EmbeddedPicturesTest(unittest.TestCase):

    def urls(self, html):
        return [p['url'] for p in embedded_pictures.found(html, BASE)]

    def test_img_tags_take_the_largest_of_a_srcset(self):
        html = ('<img src="/small.jpg" srcset="/small.jpg 400w, /large.jpg 1600w, /mid.jpg 800w" alt="A lake">'
                '<picture><source type="image/webp" srcset="/a.webp 1x, /a@2x.webp 2x"><img data-src="lazy.png"></picture>'
                '<img src="/render?id=7" title="No ending">')
        found = embedded_pictures.found(html, BASE)
        self.assertEqual([p['url'] for p in found], [
            'https://site.example/large.jpg', 'https://site.example/a@2x.webp',
            'https://site.example/product/lazy.png', 'https://site.example/render?id=7'])
        self.assertEqual((found[0]['title'], found[0]['how'], found[3]['known']), ('A lake', 'tag', True))

    def test_icons_dots_and_drawn_pictures_are_left(self):
        html = ('<img src="/pixel.gif"><img src="/logo.svg"><img src="data:image/png;base64,AAAA"><img src="">'
                '<img src="/badge.png" width="24" height="24"><img src="/assets/icons/menu.png">'
                '<img src="/favicon-32.png"><img src="/photo.jpg" width="1200">')
        self.assertEqual(self.urls(html), ['https://site.example/photo.jpg'])

    def test_page_fields_posters_styles_and_scripts(self):
        html = ('<meta property="og:image" content="/share.png">'
                '<video poster="/media/poster.jpg"></video>'
                '<div style="background-image: url(\'/bg/hero.webp\')"></div>'
                '<script type="application/ld+json">{"@type": "Article", "name": "A story",'
                ' "image": [{"url": "https://cdn.example/story.jpg"}]}</script>'
                "<script>const shots = ['/shots/one.jpg']; const css = 'url(/shots/two.png)';</script>")
        found = embedded_pictures.found(html, BASE)
        self.assertEqual([(p['url'], p['how']) for p in found], [
            ('https://site.example/share.png', 'page field'), ('https://site.example/media/poster.jpg', 'tag'),
            ('https://cdn.example/story.jpg', 'page field'), ('https://site.example/bg/hero.webp', 'style'),
            ('https://site.example/shots/one.jpg', 'script'), ('https://site.example/shots/two.png', 'script')])
        self.assertEqual(found[2]['title'], 'A story')

    def test_pictures_in_a_sites_data(self):
        data = [{'title': 'First', 'poster_url': '/m/1/poster.jpg', 'thumb_url': '/m/1/thumb.jpg', 'film': '/m/1/a.mp4'},
                {'name': 'Second', 'image': 'https://cdn.example/2.png', 'icon': '/icons/x.png'}]
        found = embedded_pictures.in_data(data, 'https://site.example/api/films')
        self.assertEqual([(p['url'], p['title'], p['field']) for p in found], [
            ('https://site.example/m/1/poster.jpg', 'First', 'poster_url'),
            ('https://site.example/m/1/thumb.jpg', 'First', 'thumb_url'),
            ('https://cdn.example/2.png', 'Second', 'image')])
        self.assertEqual(found[0]['entry'], found[1]['entry'])
        self.assertNotEqual(found[0]['entry'], found[2]['entry'])

    def test_the_largest_of_a_srcset(self):
        self.assertEqual(embedded_pictures.largest_of('a.jpg 1x, b.jpg 3x, c.jpg 2x'), 'b.jpg')
        self.assertEqual(embedded_pictures.largest_of('only.jpg'), 'only.jpg')
        self.assertEqual(embedded_pictures.largest_of(''), '')
