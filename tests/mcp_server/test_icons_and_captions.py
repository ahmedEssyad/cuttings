"""Cases met in use: icons rather than wordmarks (get_logo icon=True), and an Instagram caption given
as text when the post cannot be cropped."""

import unittest
from unittest import mock

import pytest

pytest.importorskip('mcp')
pytest.importorskip('PIL')

from PIL import Image  # noqa: E402

from cuttings.mcp_server import logo_sources, post_text  # noqa: E402
from cuttings.media import logo_marks  # noqa: E402


class TestIcons(unittest.TestCase):

    def test_a_mark_beside_its_name_is_cut_and_a_word_is_not(self):
        logo = Image.new('RGBA', (1000, 200), (0, 0, 0, 0))
        logo.paste((20, 120, 255, 255), (0, 0, 200, 200))              # the mark, taller than the letters
        for x in range(300, 1000, 120):
            logo.paste((0, 0, 0, 255), (x, 40, x + 90, 160))           # the name's letters
        self.assertEqual(logo_marks.cut_mark(logo), (0, 0, 200, 200))
        word = Image.new('RGBA', (1000, 200), (0, 0, 0, 0))
        for x in range(0, 1000, 130):
            word.paste((0, 0, 0, 255), (x, 20, x + 90, 180))           # letters alike, gaps alike
        self.assertIsNone(logo_marks.cut_mark(word))

    def test_a_white_square_around_a_mark_goes(self):
        icon = Image.new('RGB', (200, 200), (255, 255, 255))
        icon.paste((0, 90, 200), (50, 50, 150, 150))
        icon.paste((255, 255, 255), (90, 90, 110, 110))              # white inside the mark stays
        cleared = logo_marks.clear_background(icon)
        self.assertEqual(cleared.getpixel((5, 5))[3], 0)
        self.assertEqual(cleared.getpixel((100, 100)), (255, 255, 255, 255))
        self.assertIsNone(logo_marks.clear_background(Image.radial_gradient('L').convert('RGB')))

    def test_icons_a_site_names_largest_first(self):
        html = ('<link rel="icon" href="/favicon-32x32.png" sizes="32x32"><link rel="icon" type="image/svg+xml" '
                'href="/favicon.svg"><link rel="apple-touch-icon" sizes="180x180" href="/apple-touch-icon.png">'
                '<link rel="manifest" href="/manifest.json">')
        icons, manifest = logo_sources.page_icons(html, 'https://altibbi.com/')
        self.assertEqual(manifest, 'https://altibbi.com/manifest.json')
        self.assertEqual(sorted(icons, key=lambda i: -i[1])[0][0], 'https://altibbi.com/favicon.svg')
        self.assertEqual(logo_sources.manifest_icons('{"icons": [{"src": "/i512.png", "sizes": "512x512"}]}',
                                                     'https://altibbi.com/manifest.json'),
                         [('https://altibbi.com/i512.png', 512, "its site's app manifest")])

    def test_the_app_sold_by_the_company(self):
        answer = ('{"results": [{"trackName": "Grok", "sellerName": "X Corp.", "userRatingCount": 9, "artworkUrl512": '
                  '"https://a/x/512x512bb.jpg"}, {"trackName": "Altibbi", "sellerName": "ALTIBBI Limited", '
                  '"userRatingCount": 2820, "artworkUrl512": "https://a/y/512x512bb.jpg"}]}').encode()
        with mock.patch.object(logo_sources, 'get', return_value=answer):
            self.assertEqual(logo_sources.app_icon('Altibbi'), ('https://a/y/1024x1024bb.png', 'Altibbi', 'ALTIBBI Limited'))


class TestPostCaption(unittest.TestCase):

    def test_instagram_sharing_description(self):
        found = post_text.parse('NASA on Instagram: "Hello"', '12,345 likes, 67 comments - nasa on December 19, 2026: '
                                '"Our Artemis crew is ready. #Artemis". ')
        self.assertEqual((found['caption'], found['author'], found['date']),
                         ('Our Artemis crew is ready. #Artemis', 'nasa', 'December 19, 2026'))
        self.assertIn('Our Artemis crew is ready', post_text.reply(found))
        self.assertEqual(post_text.parse('NASA on Instagram: "Hello there"', '')['caption'], 'Hello there')
        self.assertEqual(post_text.reply({}), '')
