"""Entities by name, consent headlines, jobs across reconnects, saved copies."""

import asyncio
import json
import os
import time
import unittest
from unittest import mock

import pytest

from mcp.server.mcpserver.exceptions import ToolError

pytest.importorskip('mcp')

from cuttings.capture import blocking  # noqa: E402
from cuttings.mcp_server import app, jobs as mcp_server_jobs, profiles, state  # noqa: E402
from cuttings.mcp_server.saving import picture_files  # noqa: E402
from cuttings.mcp_server.tools import headline, jobs, profile  # noqa: E402
from cuttings.research import asset_evidence  # noqa: E402
from tests.support import png_file, SessionTest  # noqa: E402


EU = {'name': 'European Union', 'aliases': ['EU', 'European Commission']}
COMMISSION = {'name': 'European Commission', 'aliases': ['EC']}


class TestRemoveOnlyTheNamedEntity(SessionTest):

    def save(self, entities):
        profiles.save_profile({'entities': entities})

    def test_own_name_first_not_an_alias(self):
        self.save([dict(EU), dict(COMMISSION)])
        profile.profile(action='remove_entity', name='European Commission')
        self.assertEqual([e['name'] for e in profiles.project_entities()], ['European Union'])

    def test_alias_of_one_entity_removes_it_and_unknown_removes_nothing(self):
        self.save([dict(EU), {'name': 'Real Madrid', 'aliases': ['Real Madrid CF']}])
        profile.profile(action='remove_entity', name='Real Madrid CF')
        self.assertEqual([e['name'] for e in profiles.project_entities()], ['European Union'])
        with self.assertRaises(ToolError):
            profile.profile(action='remove_entity', name='Met Office')
        self.assertEqual(len(profiles.project_entities()), 1)

    def test_lookup_prefers_the_own_name(self):
        self.save([dict(EU), dict(COMMISSION)])
        self.assertEqual(profiles.project_entities('European Commission')[0]['name'], 'European Commission')


class TestConsentHeadline(unittest.TestCase):

    def test_consent_headings_in_several_languages(self):
        for heading in ('Your data. Your choice.', 'We value your privacy', 'Vos données, votre choix',
                        'Ihre Daten. Ihre Wahl.', 'Wir verwenden Cookies', 'Manage cookie preferences'):
            self.assertTrue(blocking.consent_heading(heading), heading)

    def test_headlines_about_privacy_are_not_notices(self):
        for heading in ('EU fines Meta over privacy failures', 'Cookies and cream: the dessert of the summer',
                        'Le Parlement européen vote la loi sur les données'):
            self.assertFalse(blocking.consent_heading(heading, 'By Jane Doe, 26 Nov 2026'), heading)

    def test_headline_card_refuses_a_consent_page(self):
        browser = mock.Mock()
        browser.execute_script.return_value = 'Your data. Your choice. We use cookies and similar technologies...'
        why = headline._consent_instead(browser, {'headline': 'Your data. Your choice.'})
        self.assertIn('consent', why)
        self.assertIsNone(headline._consent_instead(browser, {'headline': 'Storm Bert floods Valencia',
                                                                'dek': 'Rain fell for three days'},
                                                      'Storm Bert floods Valencia'))


class TestJobsSurviveAReconnect(SessionTest):

    def test_lost_and_finished_jobs_of_an_earlier_server(self):
        log = [{'id': 'job-ab1', 'what': "cross_check('fund of up to €50 billion')", 'ids': ['x'], 'project': 'test',
                'state': 'running', 'progress': 'reading 3 of 6', 'started': time.time() - 60, 'pid': 99999999},
               {'id': 'job-ab2', 'what': 'download(vid-ab3)', 'ids': ['vid-ab3'], 'project': 'test', 'state': 'done',
                'progress': 'done', 'started': time.time() - 50, 'finished': time.time() - 40, 'pid': 99999999,
                'lines': ['vid-ab3: saved videos/1.x.mp4']}]
        with open(os.path.join(self.tmp, mcp_server_jobs.JOBS_LOG), 'w') as f:
            json.dump(log, f)
        listing = jobs.job_status()
        self.assertIn('job-ab1  LOST ON RESTART', listing)
        self.assertIn("run it again: cross_check('fund of up to €50 billion')", listing)
        self.assertIn('job-ab2  done before the restart', listing)
        self.assertIn('vid-ab3: saved videos/1.x.mp4', jobs.job_status('job-ab2'))
        self.assertIn('LOST ON RESTART', jobs.cancel_job('job-ab1'))

    def test_a_job_is_logged_when_it_starts_and_ends(self):
        job = mcp_server_jobs.start_job(['a'], lambda job: ['finished a'], what='test job')
        for _ in range(250):       # the end is logged a moment after the state changes: wait for the log itself
            logged = [e for e in mcp_server_jobs.read_job_log() if e['id'] == job.id]
            if logged and logged[0]['state'] != 'running':
                break
            time.sleep(0.02)
        self.assertEqual((logged[0]['state'], logged[0]['lines'], logged[0]['what']), ('done', ['finished a'], 'test job'))
        self.session.jobs.pop(job.id, None)


class TestSmallerCopyOfASavedPicture(SessionTest):

    def test_ready_copy_made_from_the_saved_file_keeping_tags(self):
        path = png_file(os.path.join(self.session.project_dir('images'), '1.parliament.png'), 3000, 2000)
        entry = {'type': 'image', 'id': 'img-1', 'file': path, 'evidence': {'model': {'EU': {'shows': True}}}}
        self.session.change_manifest(lambda e: [dict(entry)])
        line = picture_files._ready_copy_of(dict(entry), 1200)
        saved = self.manifest()[0]
        self.assertTrue(saved['video_ready'].endswith('(1200px).jpg'), line)
        self.assertEqual(saved['evidence']['model'], {'EU': {'shows': True}})   # tag_asset answers kept
        self.assertIn('made from the saved file', line)


class TestOwnChannel(unittest.TestCase):

    def test_own_channel_is_at_least_specific(self):
        entity = {'name': 'European Parliament', 'aliases': [], 'youtube_channels': ['UCabcdef']}
        entry = {'type': 'video', 'channel': 'Some name', 'channel_id': 'UCabcdef'}
        self.assertTrue(asset_evidence.own_channel(entry, entity))
        self.assertTrue(asset_evidence.own_channel({'type': 'video', 'channel': 'European Parliament'}, entity))
        self.assertFalse(asset_evidence.own_channel({'type': 'video', 'channel': 'European Parliament fans'}, entity))
        signals = {'official': ['European Parliament'], 'picture_text': {'Other': 1}}
        verdict = asset_evidence.judge(entity, [entity, {'name': 'Other', 'aliases': []}], signals)
        self.assertTrue(verdict['shows'])
        self.assertEqual(verdict['specificity'], 'specific')


class TestProjectPerCall(SessionTest):

    def test_project_argument_holds_for_one_call(self):
        os.makedirs(os.path.join(self.tmp, 'other'))
        result = asyncio.run(app.server.call_tool('claims', {'action': 'list', 'project': 'other'}))
        self.assertIn('project other', str(result))
        self.assertEqual(self.session.project, 'test')
        with self.assertRaises(Exception):
            asyncio.run(app.server.call_tool('claims', {'action': 'list', 'project': 'missing'}))

    def test_pool_tasks_work_in_the_callers_project(self):
        state.current_call.project = 'other'
        try:
            with state.ProjectPool(max_workers=2) as pool:
                seen = list(pool.map(lambda _: self.session.project, range(3)))
        finally:
            state.current_call.project = None
        self.assertEqual(seen, ['other'] * 3)
