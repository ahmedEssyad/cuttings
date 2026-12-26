"""Credit titles, duplicates and softness advice."""

import json
import os
import shutil
import unittest
from unittest import mock

import pytest

from PIL import Image as PILImage, ImageDraw

pytest.importorskip('mcp')

from cuttings.mcp_server import metadata  # noqa: E402
from cuttings.mcp_server.tools import download as tools_download  # noqa: E402
from cuttings.media import credit_lines, sizes  # noqa: E402
from cuttings.search.videos import client  # noqa: E402
from tests.mcp_server import test_last_project  # noqa: E402


class TestCreditTitles(unittest.TestCase):

    def test_titles_without_site_names(self):
        clean = credit_lines.clean_title
        self.assertEqual(clean('Crawling | Google Search Central | Documentation | Google for Developers',
                               'Google for Developers', 'https://developers.google.com/search'), 'Crawling')
        self.assertEqual(clean('Nvidia shares surge - here is why - CNBC', 'CNBC', 'https://www.cnbc.com/x'),
                         'Nvidia shares surge - here is why')
        self.assertEqual(clean('Spider-Man - the movie', 'IMDb', 'https://www.imdb.com/x'), 'Spider-Man - the movie')
        sources = credit_lines.credit_sources([
            {'type': 'screenshot', 'source_url': 'https://developers.google.com/search', 'site': 'Google for Developers',
             'page_title': 'Crawling | Google Search Central | Documentation | Google for Developers'},
            {'type': 'quote', 'source_url': 'https://www.theguardian.com/x', 'site': 'the Guardian',
             'page_title': 'Trump made $15m | Nvidia | The Guardian', 'headline': 'Trump made up to $15m on Nvidia stock'}])
        self.assertEqual([s['title'] for s in sources], ['Crawling', 'Trump made up to $15m on Nvidia stock'])


def photo(path, size=(800, 600), seed=0):
    image = PILImage.new('RGB', size, (240, 240, 240))
    draw = ImageDraw.Draw(image)
    for i in range(12):
        x = (i * 97 + seed * 31) % size[0]
        draw.rectangle([x, i * 40, x + 120, i * 40 + 90], fill=((i * 40 + seed * 70) % 255, 80, 160))
    image.save(path, quality=92)
    return path


class TestNoDuplicates(test_last_project.ProjectTest):

    def record(self, name, path):
        rid = 'img-%d' % (len(self.session.results) + 1)
        self.session.results[rid] = {'id': rid, 'type': 'image', 'url': 'https://%s.example/p.jpg' % name,
                                     'format': 'jpg', 'query': 'q', 'cached_file': path, 'title': name}
        return rid

    def test_same_photo_from_another_address_is_not_saved_again(self):
        first = photo(os.path.join(self.tmp, 'a.jpg'))
        resized = os.path.join(self.tmp, 'b.jpg')
        PILImage.open(first).resize((400, 300)).save(resized, quality=70)    # the same photo, smaller, recompressed
        other = photo(os.path.join(self.tmp, 'c.jpg'), seed=3)               # a different picture
        exact = os.path.join(self.tmp, 'd.jpg')
        shutil.copy(first, exact)
        text = tools_download.download([self.record('news', first), self.record('cdn', resized), self.record('other', other),
                                    self.record('copy', exact)])
        self.assertIn('img-2: not saved again - the same picture is already in the project as', text)
        self.assertIn('(resized or recompressed)', text)
        self.assertIn('img-4: not saved again', text)
        self.assertNotIn('(resized', text.split('img-4:')[1])
        self.assertEqual(len(os.listdir(os.path.join(self.tmp, 'test', 'images'))), 2)
        self.assertEqual([e['title'] for e in self.manifest()], ['news', 'other'])

    def test_same_video_is_not_downloaded_again(self):
        video = os.path.join(self.session.project_dir('videos'), '1.v [abc].mp4')
        open(video, 'w').close()
        with open(os.path.join(self.tmp, 'test', 'manifest.json'), 'w') as f:
            json.dump([{'type': 'video', 'file': video, 'source_url': 'https://www.youtube.com/watch?v=bnkZlT1BWT8'}], f)
        self.session.results['vid-1'] = {'id': 'vid-1', 'type': 'video', 'url': 'https://youtu.be/bnkZlT1BWT8', 'title': 'x'}
        with mock.patch.object(client.VideoSearch, 'download_video') as download:
            text = tools_download.download(['vid-1'])
        self.assertIn('already in the project as %s' % video, text)
        download.assert_not_called()


class TestSofteningAdvice(unittest.TestCase):

    def test_advice_depends_on_what_the_site_has(self):
        warn = sizes.size_warning
        self.assertIn('download the video again at max_height=1080 (the site has 1080p; this file is 720p)',
                      warn(404, 720, (9, 16), have=720, best=1080))
        self.assertIn('already at the largest size the site offers (720p)', warn(404, 720, (9, 16), have=720, best=720))
        self.assertIn('if the site has a larger version', warn(404, 720, (9, 16)))
        self.assertEqual(metadata._best_resolution({'formats': [{'vcodec': 'avc1', 'width': 1920, 'height': 1080},
                                                                   {'vcodec': 'avc1', 'width': 720, 'height': 1280},
                                                                   {'vcodec': 'none', 'height': 2160}]}), 1080)
