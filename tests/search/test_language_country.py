"""Tests for --language and --country (google_params) in every command."""

import argparse
import unittest
from unittest import mock

from cuttings.search import google_params
from cuttings.search.images import cli, client as images_client
from cuttings.search.news import client as news_client
from cuttings.search.videos import client


class TestLanguageCodes(unittest.TestCase):

    def test_codes_and_names(self):
        for value, code in [('fr', 'fr'), ('FR', 'fr'), ('French', 'fr'), ('french', 'fr'), ('ar', 'ar'),
                            ('Arabic', 'ar'), ('Chinese (Simplified)', 'zh-CN'), ('zh-cn', 'zh-CN'),
                            ('Chinese', 'zh-CN'), ('he', 'iw'), ('Hebrew', 'iw'), ('Hindi', 'hi'), ('Farsi', 'fa')]:
            self.assertEqual(google_params.language_code(value), code, value)

    def test_every_old_image_tool_name_still_works(self):
        old_names = ['Arabic', 'Chinese (Simplified)', 'Chinese (Traditional)', 'Czech', 'Danish', 'Dutch', 'English',
                     'Estonian', 'Finnish', 'French', 'German', 'Greek', 'Hebrew', 'Hungarian', 'Icelandic', 'Italian',
                     'Japanese', 'Korean', 'Latvian', 'Lithuanian', 'Norwegian', 'Portuguese', 'Polish', 'Romanian',
                     'Russian', 'Spanish', 'Swedish', 'Turkish']
        for name in old_names:
            self.assertIn('&lr=lang_', google_params.query_params(name), name)

    def test_unknown_language(self):
        with self.assertRaises(ValueError):
            google_params.language_code('Klingon')
        with self.assertRaises(argparse.ArgumentTypeError):
            google_params.argparse_language('Klingon')

    def test_country(self):
        self.assertEqual(google_params.country_code('mr'), 'MR')
        for bad in ['France', 'F', 'F1']:
            with self.assertRaises(ValueError):
                google_params.country_code(bad)

    def test_query_params(self):
        self.assertEqual(google_params.query_params('fr', 'FR'), '&hl=fr&lr=lang_fr&gl=FR')
        self.assertEqual(google_params.query_params('Arabic', 'mr'), '&hl=ar&lr=lang_ar&gl=MR')
        # Google cannot restrict results to Hindi; only its interface language is set
        self.assertEqual(google_params.query_params('Hindi'), '&hl=hi')
        self.assertEqual(google_params.query_params(None, 'US'), '&gl=US')
        self.assertEqual(google_params.query_params(None, None), '')

    def test_accept_language(self):
        self.assertEqual(google_params.accept_language('fr'), 'fr,en;q=0.5')
        self.assertEqual(google_params.accept_language('Hebrew'), 'he,en;q=0.5')  # standard code, not Google's iw
        self.assertEqual(google_params.accept_language('English'), 'en')
        self.assertIsNone(google_params.accept_language(None))


class TestCommandsUseThem(unittest.TestCase):

    def image_arguments(self, **values):
        arguments = dict((name, None) for name in cli.args_list)
        arguments.update(values)
        return arguments

    def test_images(self):
        params = images_client.ImageSearch().build_url_parameters(self.image_arguments(language='French', country='FR',
                                                                                     color='red'))
        self.assertTrue(params.startswith('&hl=fr&lr=lang_fr&gl=FR&tbs='))
        self.assertIn('isc:red', params)

    def test_videos_and_short_videos(self):
        videos = client.VideoSearch()
        self.assertTrue(videos.build_search_url('nvidia', language='es', country='MX').endswith('&udm=7&hl=es&lr=lang_es&gl=MX'))
        self.assertIn('&udm=short_vids&hl=ar&lr=lang_ar', videos.build_search_url('nvidia', short=True, language='ar'))

    def test_news(self):
        url = news_client.NewsSearch().build_search_url('nvidia', time_filter='past-7-days', language='ar', country='MR')
        self.assertEqual(url, 'https://www.google.com/search?q=nvidia&tbm=nws&hl=ar&lr=lang_ar&gl=MR&tbs=qdr:w')

    def test_chrome_asks_sites_for_the_language(self):
        with mock.patch('selenium.webdriver.Chrome') as chrome, \
                mock.patch('webdriver_manager.chrome.ChromeDriverManager') as manager:
            manager.return_value.install.return_value = '/fake/chromedriver'
            images_client.ImageSearch().start_browser(None, False, None, None, 'fr')
        options = chrome.call_args[1]['options']
        self.assertIn('--lang=fr', options.arguments)
        self.assertEqual(options.experimental_options['prefs'], {'intl.accept_languages': 'fr,en;q=0.5'})


if __name__ == '__main__':
    unittest.main()
