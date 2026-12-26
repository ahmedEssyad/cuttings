"""download: results saved into the project."""

import os

import pytest

pytest.importorskip('mcp')
pytest.importorskip('PIL')

from cuttings.mcp_server.tools import download, project  # noqa: E402
from tests import support  # noqa: E402


class TestDownload(support.SessionTest):

    def test_image_saved_with_its_source_in_the_manifest(self):
        cache = os.path.join(self.tmp, 'cached.part')
        support.png_file(cache, 640, 480)
        self.session.results['img-1'] = {
            'id': 'img-1', 'type': 'image', 'query': 'nvidia gpu', 'url': 'https://www.nvidia.com/x/rtx-board.png',
            'page': '', 'site': 'nvidia.com', 'title': '', 'format': 'png', 'width': 640, 'height': 480,
            'cached_file': cache, 'license_hint': 'unknown - check before use'}
        text = download.download(['img-1', 'img-9'])
        self.assertIn('img-1: saved', text)
        self.assertIn('img-9: unknown id', text)
        saved = os.path.join(self.tmp, 'test', 'images', '1.rtx-board.png')
        self.assertTrue(os.path.isfile(saved))
        entry = self.manifest()[0]
        self.assertEqual((entry['type'], entry['site'], entry['source_url'], entry['license_hint']),
                         ('image', 'nvidia.com', 'https://www.nvidia.com/x/rtx-board.png', 'unknown - check before use'))
        self.assertIn('added', entry)

    def test_set_project(self):
        text = project.set_project('Nvidia: CEO story')
        self.assertIn(os.path.join(self.tmp, 'Nvidia_ CEO story'), text)
