"""search_commons, get_logo, cross_check, notes, the manifest, ready copies."""

import json
import os
import shutil
import tempfile
import unittest
from unittest import mock

import pytest

from mcp.server.mcpserver.exceptions import ToolError
from PIL import Image as PILImage

pytest.importorskip('mcp')

from cuttings.mcp_server import browsing, jobs, logo_files, safety, searches, state  # noqa: E402
from cuttings.mcp_server.tools import (  # noqa: E402
    commons, cross_check, download, frames, manifest as tools_manifest, pages as tools_pages, privacy,
    project)


def commons_reply(*items):
    pages = {}
    for index, (title, mime, licence, artist) in enumerate(items, 1):
        pages[str(-index)] = {'title': title, 'index': index, 'imageinfo': [{
            'url': 'https://upload.wikimedia.org/x/%d' % index, 'descriptionurl': 'https://commons.wikimedia.org/wiki/' + title,
            'thumburl': 'https://upload.wikimedia.org/thumb/%d.png' % index, 'width': 1745, 'height': 2324, 'mime': mime,
            'extmetadata': {'LicenseShortName': {'value': licence}, 'LicenseUrl': {'value': 'https://creativecommons.org/licenses/by-sa/4.0'},
                            'Artist': {'value': artist}, 'AttributionRequired': {'value': 'true'},
                            'Restrictions': {'value': 'personality'}, 'ImageDescription': {'value': '<p>Jensen Huang at Stanford</p>'}}}]}
    return {'query': {'pages': pages}}


class ToolTest(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp)
        session = state.session
        saved = (session.projects, session.project, session.results, session.reserved, session.articles)
        self.addCleanup(lambda: [setattr(session, k, v) for k, v in
                                 zip(('projects', 'project', 'results', 'reserved', 'articles'), saved)])
        session.projects, session.project, session.results, session.reserved, session.articles = self.tmp, 'test', {}, {}, {}
        self.session = session

    def manifest(self):
        with open(os.path.join(self.tmp, 'test', 'manifest.json')) as f:
            return json.load(f)


class TestCommonsAndLogos(ToolTest):

    def test_search_commons_rows_and_download_keep_the_licence(self):
        reply = commons_reply(('File:Jensen Huang Stanford.jpg', 'image/jpeg', 'CC BY-SA 4.0', 'Anders Eidesvik'))
        with mock.patch.object(browsing, 'fetch_json', return_value=reply), \
                mock.patch.object(self.session.images, 'open_url', side_effect=Exception('offline')):
            text = commons.search_commons('Jensen Huang')[0]
        self.assertIn('1745x2324 jpg  CC BY-SA 4.0 - by Anders Eidesvik (attribution required)', text)
        record = next(iter(self.session.results.values()))
        self.assertEqual((record['site'], record['author'], record['license']), ('Wikimedia Commons', 'Anders Eidesvik', 'CC BY-SA 4.0'))
        with self.assertRaises(ToolError):
            commons.search_commons('x', kind='video')

    def test_logo_is_a_transparent_png_of_the_asked_size(self):
        rendered = os.path.join(self.tmp, 'rendered.part')
        logo = PILImage.new('RGBA', (1280, 400), (0, 0, 0, 0))
        logo.paste((255, 90, 95, 255), (100, 100, 400, 300))
        logo.save(rendered, 'PNG')
        replies = {'wbsearchentities': {'search': [{'id': 'Q63327', 'label': 'Airbnb', 'description': 'online platform'}]},
                   'EntityData': {'entities': {'Q63327': {'labels': {'en': {'value': 'Airbnb'}},
                                  'claims': {'P154': [{'rank': 'normal', 'mainsnak': {'datavalue': {'value': 'Airbnb Logo.svg'}}}]}}}},
                   'titles=File': commons_reply(('File:Airbnb Logo.svg', 'image/svg+xml', 'Public domain', 'Airbnb'))}
        fetch = lambda url: next(v for k, v in replies.items() if k in url)
        svg = os.path.join(self.tmp, 'svg.part')
        open(svg, 'w').write('<svg/>')
        with mock.patch.object(browsing, 'fetch_json', side_effect=fetch), \
                mock.patch.object(self.session.images, 'fetch_to_file', side_effect=[('success', '', rendered), ('success', '', svg)]):
            text, image = commons.get_logo('Airbnb')
        self.assertIn('Logo of Airbnb (Q63327, online platform)', text)
        self.assertIn('(1024x320, transparent background)', text)
        folder = os.path.join(self.tmp, 'test', 'logos')
        self.assertEqual(sorted(os.listdir(folder)), ['Airbnb logo.png', 'Airbnb logo.svg'])
        self.assertEqual(PILImage.open(os.path.join(folder, 'Airbnb logo.png')).mode, 'RGBA')
        entry = self.manifest()[0]
        self.assertEqual((entry['type'], entry['wikidata']), ('logo', 'Q63327'))
        self.assertIn('trademark', entry['license_hint'])

    def test_dark_logo_gets_a_white_version(self):
        dark = PILImage.new('RGBA', (200, 80), (0, 0, 0, 0))
        dark.paste((10, 10, 10, 255), (20, 20, 180, 60))
        self.assertLess(logo_files.tone(dark), 0.1)
        white = logo_files.recolour(dark, (255, 255, 255))
        self.assertEqual(white.getpixel((100, 40)), (255, 255, 255, 255))
        self.assertEqual(white.getpixel((5, 5))[3], 0)  # still transparent around it


class TestCrossCheck(ToolTest):

    def test_figures_grouped_across_outlets(self):
        records = [{'id': 'news-%d' % i, 'type': 'news', 'source': source, 'link': 'https://%s.example/a' % i}
                   for i, source in enumerate(['CNBC', 'Fox Business', 'CNBC', 'Reuters', 'NYT'], 1)]
        texts = {1: 'Anthropic raised $93.5 billion in its IPO, plus $26 billion bought by tech giants. '
                    'The Anthropic IPO beat SpaceX\u2019s $75 billion listing and Facebook\u2019s 2012 IPO of $16 billion.',
                 2: 'The Anthropic IPO raised $81.3B, according to filings.',
                 4: 'Anthropic’s IPO raised $93.5bn on Wednesday.'}

        def read(article_id):
            number = int(article_id.split('-')[1])
            if number == 5:
                return 'Title: x\nStatus: paywall - subscription'
            record = self.session.results[article_id]
            self.session.articles[record['link']] = ('header', texts[number])
            return 'Title: x\nStatus: ok'
        for record in records:
            self.session.results[record['id']] = record
        with mock.patch.object(searches, 'news_records', return_value=records), \
                mock.patch.object(tools_pages, 'read_article', side_effect=read) as reader:
            text = cross_check.cross_check('Anthropic IPO raised', sources=4, background=False)
        self.assertEqual([c[0][0] for c in reader.call_args_list], ['news-1', 'news-2', 'news-4', 'news-5'])  # one per outlet
        self.assertIn('read 3 articles (CNBC, Fox Business, Reuters); skipped: NYT (paywall)', text)
        self.assertIn('1. $93.5 billion - 2 sources: CNBC, Reuters', text)
        self.assertIn('$81.3 billion - 1 source: Fox Business', text)
        self.assertIn('Fox Business: "The Anthropic IPO raised $81.3B, according to filings." https://2.example/a', text)
        self.assertIn('Left out, probably about something else: $16 billion (Facebook); $75 billion (SpaceX)', text)
        self.assertNotIn('$75 billion - ', text)
        with mock.patch.object(jobs, 'start_job', return_value=mock.Mock(id='job-9')) as start:
            self.assertIn("job_status('job-9')", cross_check.cross_check('Anthropic IPO raised'))
        self.assertIs(start.call_args[0][1], cross_check._cross_check)
        with self.assertRaises(ToolError):
            cross_check.cross_check('the of 93')


class TestNotesAndWarnings(ToolTest):

    def test_notes_add_read_replace_and_shown_on_resume(self):
        self.assertIn('No notes yet', project.notes())
        project.notes('add', 'Trust is the angle', section='Story angle')
        project.notes('add', 'IPO raised $93.5bn (CNBC, Reuters)', section='Numbers checked')
        text = project.notes('add', 'Which Fox figure?', section='Open questions')
        self.assertRegex(text, r'## Story angle\n- Trust is the angle \(\d+ \w+\)\n\n## Numbers checked\n- IPO raised')
        project.notes('add', 'B-roll: Nasdaq', section='Shots')  # a new section
        self.assertIn('## Shots\n- B-roll: Nasdaq', project.notes())
        self.assertIn('Notes (notes.md):\n# Notes: test', project.session_status())
        self.assertIn('Notes (notes.md)', project.set_project('test'))
        project.notes('replace', '# Short')
        self.assertEqual(project.notes(), '# Short\n')
        with self.assertRaises(ToolError):
            project.notes('delete', 'x')

    def test_video_frames_warns_about_listed_people(self):
        privacy.do_not_show('add', 'Jane Doe')
        video = os.path.join(self.session.project_dir('videos'), '1.v.mp4')
        open(video, 'w').close()
        with open(os.path.join(self.tmp, 'test', 'manifest.json'), 'w') as f:
            json.dump([{'type': 'video', 'file': video, 'title': 'Interview: Jane Doe speaks'}], f)
        lines = frames._video_warnings(os.path.realpath(video), 0, 60)
        self.assertIn('Do-not-show: Jane Doe is named in the title of this video', lines[0])
        self.assertEqual(len(lines), 1)
        data = {'source': os.path.realpath(video), 'source_size': 0, 'words': [[30.0, 30.3, 'Jane'], [30.3, 30.6, 'Doe'],
                                                                             [300.0, 300.3, 'Jane'], [300.3, 300.6, 'Doe']]}
        with open(os.path.join(self.session.project_dir('transcripts'), '1.v.json'), 'w') as f:
            json.dump(data, f)
        lines = frames._video_warnings(os.path.realpath(video), 0, 60)
        self.assertIn('Do-not-show: Jane Doe is named at 0:30', lines[1])  # only moments in the frames' range


class TestManifestUpkeep(ToolTest):

    def write(self, entries):
        os.makedirs(os.path.join(self.tmp, 'test'), exist_ok=True)
        with open(os.path.join(self.tmp, 'test', 'manifest.json'), 'w') as f:
            json.dump(entries, f)

    def test_forget_bad_entries_and_credit_only_what_was_used(self):
        shot = os.path.join(self.session.project_dir('screenshots'), '1.quote - cnbc.com - x.png')
        open(shot, 'w').close()
        self.write([{'type': 'quote', 'file': shot, 'source_url': 'https://www.cnbc.com/a', 'site': 'CNBC'},
                    {'type': 'quote', 'file': '/p/2.quote - nyt.png', 'source_url': 'https://www.nytimes.com/b', 'site': 'NYT'},
                    {'type': 'image', 'file': '/p/3.jpg', 'source_url': 'https://x.org/3.jpg', 'site': 'Reuters'}])
        self.assertIn('Sources: NYT, Reuters', tools_manifest.credits('tiktok', used=['3.jpg', '2.quote - nyt.png']))
        text = tools_manifest.forget(['screenshots/1.quote - cnbc.com - x.png', '2.quote - nyt.png'], delete=True)
        self.assertIn('quote %s (file deleted)' % shot, text)
        self.assertIn('2.quote - nyt.png (file not deleted', text)
        self.assertEqual([e['site'] for e in self.manifest()], ['Reuters'])
        self.assertFalse(os.path.exists(shot))
        self.assertIn('None of', tools_manifest.forget(['nothing.png']))

    def test_refresh_fills_videos_and_their_clips_and_removes_leftovers(self):
        videos = self.session.project_dir('videos')
        for name in ('4.US stocks [abc].mp4', '4.US stocks [abc].f616.mp4', '5.x [d].mp4.part'):
            open(os.path.join(videos, name), 'w').close()
        video = os.path.join(videos, '4.US stocks [abc].mp4')
        self.write([{'type': 'video', 'file': video, 'source_url': 'https://www.youtube.com/watch?v=abc', 'title': 'US stocks ...',
                     'site': 'YouTube', 'added': 'a'},
                    {'type': 'clip', 'file': '/p/clips/1.mp4', 'source_file': video, 'site': 'YouTube', 'added': 'b'}])
        fake = mock.MagicMock()
        fake.YoutubeDL.return_value.__enter__.return_value.extract_info.return_value = {
            'title': 'US stocks surge as Jensen Huang returns', 'uploader': 'The Hindu', 'upload_date': '20261123',
            'extractor_key': 'Youtube', 'webpage_url': 'https://www.youtube.com/watch?v=abc'}
        job = jobs.Job(['manifest'], 'test')
        with mock.patch.dict('sys.modules', {'yt_dlp': fake}), mock.patch.object(safety, 'url_problem', return_value=None):
            tools_manifest._refresh_job(job, 'test')
        video_entry, clip = self.manifest()
        self.assertEqual((video_entry['channel'], video_entry['title'], video_entry['published']),
                         ('The Hindu', 'US stocks surge as Jensen Huang returns', '2026-11-23'))
        self.assertIn('standard YouTube licence', video_entry['license_hint'])
        self.assertEqual(clip['channel'], 'The Hindu')                  # the clip credits its video
        self.assertEqual(sorted(os.listdir(videos)), ['4.US stocks [abc].mp4'])
        self.assertTrue(any('f616' in line for line in job.lines))


class TestVideoReadyCopies(ToolTest):

    def picture(self, name, size, mode='RGB', orientation=None):
        path = os.path.join(self.tmp, name)
        image = PILImage.new(mode, size, (200, 30, 30, 128) if mode == 'RGBA' else (200, 30, 30))
        if orientation:
            exif = image.getexif()
            exif[0x0112] = orientation
            image.save(path, 'JPEG', exif=exif.tobytes())
        else:
            image.save(path, 'PNG' if mode == 'RGBA' else 'JPEG')
        self.session.results['img-%d' % len(self.session.results)] = {
            'id': 'img-%d' % len(self.session.results), 'type': 'image', 'url': 'https://x.org/a/%s' % name,
            'format': 'png' if mode == 'RGBA' else 'jpg', 'query': 'q', 'cached_file': path, 'title': name}
        return 'img-%d' % (len(self.session.results) - 1)

    def test_copy_next_to_the_original(self):
        big = self.picture('big.jpg', (4000, 3000))
        logo = self.picture('logo.png', (3000, 1000), 'RGBA')
        small = self.picture('small.jpg', (1200, 800))
        text = download.download([big, logo, small], max_px=2400)
        folder = os.path.join(self.tmp, 'test', 'images')
        self.assertEqual(set(os.listdir(folder)), {'1.big.jpg', '1.big (2400px).jpg', '2.logo.png', '2.logo (2400px).png',
                                                  '3.small.jpg'})
        self.assertEqual(PILImage.open(os.path.join(folder, '1.big.jpg')).size, (4000, 3000))       # original kept
        self.assertEqual(PILImage.open(os.path.join(folder, '1.big (2400px).jpg')).size, (2400, 1800))
        self.assertEqual(PILImage.open(os.path.join(folder, '2.logo (2400px).png')).mode, 'RGBA')  # transparency kept
        self.assertIn('video-ready: the original (already 1200x800: no copy needed)', text)
        entries = self.manifest()
        self.assertEqual(os.path.basename(entries[0]['video_ready']), '1.big (2400px).jpg')
        self.assertEqual(entries[2]['video_ready'], entries[2]['file'])
        with self.assertRaises(ToolError):
            download.download([big], max_px=50)

    def test_phone_photo_is_turned_upright(self):
        turned = self.picture('phone.jpg', (1600, 1200), orientation=6)  # stored sideways, shown portrait
        download.download([turned], max_px=2400)
        copy = os.path.join(self.tmp, 'test', 'images', '1.phone (2400px).jpg')
        self.assertEqual(PILImage.open(copy).size, (1200, 1600))

    def test_background_downloads_pass_it_on(self):
        with mock.patch.object(jobs, 'start_job', return_value=mock.Mock(id='job-1', ids=['img-1'])) as start:
            download.download(['img-1'], background=True, max_px=1920)
        self.assertEqual(start.call_args[0][-1], 1920)
