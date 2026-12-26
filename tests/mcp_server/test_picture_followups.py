"""What follows a picture search: a larger copy fetched and checked, the batch table, and the other tools
using the result (asset checks, script checks, credits, download)."""
import io
import os
import random
import shutil
import tempfile
import time
import unittest
from unittest import mock

import pytest

pytest.importorskip('mcp')
pytest.importorskip('cv2')

from PIL import Image, ImageFilter  # noqa: E402

from cuttings.mcp_server import picture_copies, picture_queries, versions  # noqa: E402
from cuttings.mcp_server.tools import download as tools_download  # noqa: E402
from cuttings.mcp_server.tools import picture_search, project as tools_project  # noqa: E402
from cuttings.media import credit_lines  # noqa: E402
from cuttings.research import line_evidence  # noqa: E402
from tests.mcp_server.test_picture_search import data_address  # noqa: E402
from tests.research.test_picture_match import scene  # noqa: E402
from tests.support import SessionTest  # noqa: E402


def detailed(seed, size=(1600, 1200)):
    """A picture with real fine detail at its own size."""
    rng = random.Random(seed)
    fine = Image.frombytes('L', size, bytes(rng.randrange(256) for _ in range(size[0] * size[1])))
    return Image.blend(scene(seed, size).convert('L'), fine.filter(ImageFilter.GaussianBlur(0.6)), 0.5).convert('RGB')


class TestLargerCopy(SessionTest):

    def setUp(self):
        super().setUp()
        self.real = detailed(2)
        self.ours = self.real.resize((800, 600), Image.LANCZOS)
        self.files = {}
        patches = [mock.patch.object(picture_copies.safety, 'url_problem', return_value=None),
                   mock.patch.object(self.session.images, 'open_url', side_effect=self.page),
                   mock.patch.object(self.session.images, 'fetch_to_file', side_effect=self.fetch)]
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)

    def page(self, address, *args, **kwargs):
        html = ('<meta property="og:image" content="/img/social.jpg"><img src="/img/logo.png">'
                '<img src="https://cdn.site.example/img/big-1600x1200.jpg">')
        return io.BytesIO(html.encode())

    def fetch(self, url, folder, **kwargs):
        picture = self.files.get(url.rsplit('/', 1)[1])
        if picture is None:
            return 'fail', 'HTTP 404', None
        path = os.path.join(folder, 'tmp-%d.jpg' % len(os.listdir(folder)))
        picture.save(path, 'JPEG', quality=88)
        return 'success', '', path

    def card(self):
        return {'title': 'Big', 'site': 'Site', 'address': 'https://site.example/post', 'width': 1600, 'height': 1200,
                'match': {'kind': 'same', 'covers': 1.0, 'extra': 0.0}}

    def test_a_real_larger_copy_gets_an_id_to_download(self):
        self.files = {'social.jpg': scene(9, (1200, 630)), 'big-1600x1200.jpg': self.real}
        detail = picture_copies.verify(self.card(), self.ours, 'img-1')['detail']
        self.assertEqual((detail['verdict'], detail['picture']),
                         ('more detail', 'https://cdn.site.example/img/big-1600x1200.jpg'))
        record = self.session.results[detail['id']]
        self.assertEqual((record['larger_version_of'], record['page'], os.path.isfile(record['cached_file'])),
                         ('img-1', 'https://site.example/post', True))
        self.assertEqual(len(os.listdir(self.session.project_dir('.cache'))), 1)     # the others are removed

    def test_an_enlarged_copy_is_said_and_not_kept(self):
        self.files = {'big-1600x1200.jpg': self.ours.resize((1600, 1200), Image.LANCZOS)}
        detail = picture_copies.verify(self.card(), self.ours)['detail']
        self.assertEqual((detail['verdict'], 'id' in detail), ('enlarged', False))
        self.assertEqual(os.listdir(self.session.project_dir('.cache')), [])

    def test_not_found_is_not_verified(self):
        self.files = {'social.jpg': scene(9, (1600, 1200))}                          # another picture
        self.assertEqual(picture_copies.verify(self.card(), self.ours)['detail']['verdict'], 'not verified')
        no_address = picture_copies.verify(dict(self.card(), address=None), self.ours)['detail']
        self.assertIn('not looked up', no_address['why'])

    def test_the_larger_copy_is_saved_next_to_ours(self):
        folder = self.session.project_dir('images')
        ours_path = os.path.join(folder, '1.ours.jpg')
        self.ours.save(ours_path, 'JPEG', quality=90)
        from cuttings.mcp_server import imaging
        digest, picture_hash = imaging.fingerprint(ours_path)
        self.session.change_manifest(lambda e: e + [{'type': 'image', 'id': 'img-1', 'file': ours_path,
                                                     'source_url': 'https://a.example/o.jpg', 'sha256': digest,
                                                     'dhash': picture_hash}])
        self.files = {'big-1600x1200.jpg': self.real}
        detail = picture_copies.verify(self.card(), self.ours, 'img-1')['detail']
        text = tools_download.download([detail['id']])
        self.assertIn('saved', text)
        saved = [e for e in self.manifest() if e.get('larger_version_of') == 'img-1']
        self.assertEqual((len(saved), saved[0]['page'], os.path.isfile(ours_path)), (1, 'https://site.example/post', True))
        self.assertNotEqual(saved[0]['file'], ours_path)


class TestBatch(SessionTest):

    def setUp(self):
        super().setUp()
        folder = self.session.project_dir('images')
        entries = []
        for number in (1, 2, 3):
            path = os.path.join(folder, '%d.p.jpg' % number)
            scene(number).save(path, 'JPEG', quality=90)
            entries.append({'type': 'image', 'id': 'img-%d' % number, 'file': path, 'sha256': 'sha%d' % number,
                            'site': 'News Site', 'source_url': 'https://news.example/%d.jpg' % number})
        entries[2]['source_url'] = None
        self.session.change_manifest(lambda e: e + entries)
        self.entries = entries
        self.searched = []

    def cards(self, address, tool=None):
        number = int(address.rsplit('/', 1)[1][0])
        self.searched.append(number)
        return [{'link': 'https://www.google.com/goto?url=%d' % number, 'title': 'File photo', 'site': 'Reuters',
                 'date': '2020-02-0%d' % number, 'width': 900, 'height': 600,
                 'thumbnail': data_address(scene(number).resize((250, 167)))}]

    def run_batch(self, **kwargs):
        with mock.patch.object(picture_queries, 'lens_cards', side_effect=self.cards), \
                mock.patch.object(picture_queries.links, 'google_link',
                                  side_effect=lambda link, tool=None: ('https://www.reuters.com/p' + link[-1], '')), \
                mock.patch.object(picture_queries, 'archived', return_value=(None, None)):
            return picture_search.search_by_picture(**kwargs)

    def test_used_pictures_first_within_the_budget_and_one_table(self):
        with mock.patch.object(picture_search.jobs, 'start_job') as start:
            start.return_value = mock.Mock(id='job-1')
            self.run_batch(item='all', used=['img-2'], budget=1, story_date='2026-11-05')
        work, entries, skipped = start.call_args[0][1:4]
        self.assertEqual(([e['id'] for e in entries], len(skipped)), (['img-2', 'img-1'], 1))
        self.assertIn('never uploaded without', skipped[0])
        with mock.patch.object(picture_queries, 'lens_cards', side_effect=self.cards), \
                mock.patch.object(picture_queries.links, 'google_link',
                                  side_effect=lambda link, tool=None: ('https://www.reuters.com/p' + link[-1], '')), \
                mock.patch.object(picture_queries, 'archived', return_value=(None, None)):
            text = '\n'.join(work(None, *start.call_args[0][2:]))
            self.assertEqual(self.searched, [2])                                     # the used one, then the budget ends
            self.assertIn('OLDER PICTURES (1):\n  img-2: seen by 2020-02-02 on Reuters', text)
            self.assertIn('Origin differs from where it was downloaded (1):\n  img-2: Reuters (likely', text)
            self.assertIn('Credits to fix', text)
            self.assertIn('img-2: Reuters, via News Site', text)
            self.assertIn('over the budget (search_by_picture again continues) (1):\n  img-1', text)
            self.assertIn('Skipped (1):\n  img-3 has no public address', text)
            again = '\n'.join(work(None, *start.call_args[0][2:]))                   # img-2 is free now
            self.assertEqual(self.searched, [2, 1])
            self.assertIn('2 pictures searched', again)

    def test_credits_and_checks_use_the_result(self):
        self.run_batch(item='img-1', story_date='2026-11-05')
        entry = [e for e in self.manifest() if e['id'] == 'img-1'][0]
        sources = credit_lines.credit_sources([entry])
        self.assertEqual(sources[0]['name'], 'Reuters, via News Site')
        possible = dict(entry, picture_search=dict(entry['picture_search'],
                                                   origin=dict(entry['picture_search']['origin'], confidence='possible')))
        self.assertEqual(credit_lines.credit_sources([possible])[0]['name'], 'News Site')


class TestFilePhotos(unittest.TestCase):

    search = {'earliest': {'date': '2023-07-19'}, 'older_than_story': {'days': 1205, 'story_date': '2026-11-05'}}

    def test_an_older_picture_is_a_file_photo(self):
        evidence = {'date': '2026-11-01', 'verdicts': {
            'AMD': {'shows': True, 'specificity': 'exact', 'reasons': ['named']},
            'Intel': {'shows': True, 'specificity': 'exact', 'reasons': ['Claude looked: yes']}},
            'model': {'Intel': {'shows': True}}}
        found = line_evidence.with_picture_search(evidence, self.search)
        self.assertEqual((found['date'], found['verdicts']['AMD']['specificity']), ('2023-07-19', 'specific'))
        self.assertIn('file photo: seen 1205 days before the story', found['verdicts']['AMD']['reasons'])
        self.assertEqual(found['verdicts']['Intel']['specificity'], 'exact')          # Claude's answer stands
        again = line_evidence.with_picture_search(found, self.search)
        self.assertEqual(len(again['verdicts']['AMD']['reasons']), 2)                # said once
        self.assertEqual(line_evidence.with_picture_search(evidence, None)['verdicts'], evidence['verdicts'])

    def test_a_line_about_now_over_an_older_picture(self):
        record = {'verdicts': {'AMD': {'shows': True, 'specificity': 'specific', 'reasons': []}},
                  'older': self.search['older_than_story']}
        entities = [{'name': 'AMD', 'aliases': []}]

        def dates(line, record=record):
            return [text for kind, text in line_evidence.check_line(line, [('img-1', record)], entities) if kind == 'date']
        self.assertIn('OLDER PICTURE (seen 1205 days before the story); the line says "today"',
                      dates('AMD today reported a record quarter')[0])
        self.assertTrue(dates('AMD just announced its new accelerator'))
        self.assertTrue(dates("AMD vient d'annoncer un trimestre record"))
        self.assertEqual(dates('AMD opened an office in New York'), [])
        self.assertEqual(dates('AMD makes processors'), [])
        self.assertEqual(dates('AMD today reported', dict(record, older=None)), [])


class TestVersion(SessionTest):

    def test_an_update_under_a_running_server_is_said(self):
        root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, root)
        with open(os.path.join(root, 'a.py'), 'w') as f:
            f.write('x = 1\n')
        self.assertIsNone(versions.changed_since_start(root, started=time.time() + 60))
        self.assertIsNotNone(versions.changed_since_start(root, started=time.time() - 3600))
        with mock.patch.object(versions, 'changed_since_start', return_value=time.time()):
            self.assertIn('Reconnect the MCP server', versions.line())
        with mock.patch.object(versions, 'changed_since_start', return_value=None):
            text = tools_project.session_status()
        self.assertIn('Tool version: ', text)
        self.assertNotIn('Reconnect', text)
