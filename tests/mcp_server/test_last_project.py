"""The project a new session starts in."""

import json
import os
import shutil
import tempfile
import unittest
from unittest import mock

import pytest

pytest.importorskip('mcp')

from cuttings.mcp_server import sessions, state  # noqa: E402
from cuttings.mcp_server.tools import project  # noqa: E402


class ProjectTest(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp)
        session = state.session
        saved = (session.projects, session.project, session.results, session.reserved, session.project_source)
        self.addCleanup(lambda: [setattr(session, k, v) for k, v in
                                 zip(('projects', 'project', 'results', 'reserved', 'project_source'), saved)])
        session.projects, session.project, session.results, session.reserved = self.tmp, 'test', {}, {}
        self.session = session

    def manifest(self):
        with open(os.path.join(self.tmp, 'test', 'manifest.json')) as f:
            return json.load(f)


class TestLastProject(ProjectTest):

    def test_a_reconnect_starts_in_the_last_project(self):
        project.set_project('crazy-week-nov-2026')
        with mock.patch.dict(os.environ, {'CUTTINGS_PROJECTS': self.tmp}):
            os.environ.pop('CUTTINGS_PROJECT', None)
            restarted = sessions.Session()
        self.assertEqual((restarted.project, restarted.project_source), ('crazy-week-nov-2026', 'the project used last'))
        with mock.patch.dict(os.environ, {'CUTTINGS_PROJECTS': self.tmp, 'CUTTINGS_PROJECT': 'other'}):
            self.assertEqual(sessions.Session().project, 'other')  # an explicit setting wins
        self.assertIn('(chosen with set_project)', project.session_status())

    def test_without_a_saved_choice_the_most_recent_project_is_resumed(self):
        # the first start after an update: nothing saved yet, but the user worked in a project
        for name, age in (('old', 3000), ('crazy-week', 10)):
            os.makedirs(os.path.join(self.tmp, name))
            path = os.path.join(self.tmp, name, 'manifest.json')
            open(path, 'w').write('[]')
            os.utime(path, (os.path.getmtime(path) - age,) * 2)
        with mock.patch.dict(os.environ, {'CUTTINGS_PROJECTS': self.tmp}):
            os.environ.pop('CUTTINGS_PROJECT', None)
            started = sessions.Session()
        self.assertEqual(started.project, 'crazy-week')
        self.assertIn('no saved choice', started.project_source)

    def test_saving_into_a_project_remembers_it(self):
        self.session.remembered = None
        self.session.add_to_manifest({'type': 'image', 'file': '/p/1.jpg'})
        with open(os.path.join(self.tmp, '.last_project')) as f:
            self.assertEqual(f.read().strip(), 'test')
