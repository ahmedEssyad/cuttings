"""Shared test helpers: a project session in a temporary folder, small pictures, a fake Chrome."""

import io
import json
import os
import shutil
import tempfile
import unittest
from unittest import mock

import pytest

from PIL import Image as PILImage

pytest.importorskip('mcp')
pytest.importorskip('PIL')

from cuttings.browser import google_lane  # noqa: E402
from cuttings.mcp_server import state  # noqa: E402


def png_file(path, width, height, color='red'):
    PILImage.new('RGB', (width, height), color).save(path, 'PNG')
    return path


def jpeg_size(image):
    picture = PILImage.open(io.BytesIO(image.data))
    return picture.format, picture.size


class SessionTest(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp)
        self.session = state.session
        self.saved = (self.session.projects, self.session.project, self.session.results,
                      self.session.counters, self.session.cache, self.session.articles, self.session.browser,
                      self.session.tag, self.session.reserved)
        self.session.projects, self.session.project = self.tmp, 'test'
        self.session.results, self.session.counters, self.session.cache, self.session.articles = {}, {}, {}, {}
        self.session.browser, self.session.tag, self.session.reserved = None, '', {}
        # never the real profile (another session may be using it)
        # never the real Google browser or the computer's Google lane and log
        profile = mock.patch.multiple(self.session, chrome_profile=os.path.join(self.tmp, 'profile'),
                                      profile_copy=None, profile_note='', google=None,
                                      google_note='not in tests',
                                      lane=google_lane.GoogleLane(os.path.join(self.tmp, '.google'),
                                                                                spacing=0))
        profile.start()
        self.addCleanup(profile.stop)
        self.addCleanup(self.restore)

    def restore(self):
        (self.session.projects, self.session.project, self.session.results, self.session.counters,
         self.session.cache, self.session.articles, self.session.browser, self.session.tag,
         self.session.reserved) = self.saved

    def manifest(self):
        with open(os.path.join(self.tmp, 'test', 'manifest.json')) as f:
            return json.load(f)


# ------------------------------------------------------------------ browser modes
class FakeChrome(object):
    """A Chrome that is alive and remembers whether it has a window."""

    def __init__(self, visible):
        self.visible = visible
        self.current_url = 'https://www.google.com/'
        self.page_source = '<html></html>'
        self.quit_called = False

    def quit(self):
        self.quit_called = True

    def execute_cdp_cmd(self, command, params):
        return {}
