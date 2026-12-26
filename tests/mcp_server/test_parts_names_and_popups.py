"""Cases met in use: parts of a YouTube video refused to ffmpeg, short file names,
an older X post, LA Times' terms notice over a quote, openai.com's 403 left in front, an empty middle in a
headline crop."""

import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

import pytest

from mcp.server.mcpserver.exceptions import ToolError

pytest.importorskip('mcp')
pytest.importorskip('PIL')

from cuttings.capture import blocking  # noqa: E402
from cuttings.mcp_server import metadata, post_lookup, social_reading  # noqa: E402
from cuttings.mcp_server.saving import file_names  # noqa: E402
from cuttings.mcp_server.tools import download, quote  # noqa: E402
from cuttings.search.videos import client as videos_client  # noqa: E402
from tests import support  # noqa: E402
from tests.mcp_server.test_browser_modes import ModeTest  # noqa: E402

CODE_8 = 'ERROR: ffmpeg exited with code 8'


class TestPartRefusedToFfmpeg(unittest.TestCase):
    """ffmpeg exits with the low byte of its error; every HTTP error (AVERROR_HTTP_*) gives 8."""

    def run_with(self, errors):
        fake, seen = mock.MagicMock(), []
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp)
        saved = support.png_file(os.path.join(tmp, '1.clip.mp4'), 4, 4)

        def youtube_dl(options):
            seen.append(dict(options))
            return fake.instance
        fake.YoutubeDL.side_effect = youtube_dl
        fake.instance.__enter__.return_value.extract_info.side_effect = (
            [Exception(e) for e in errors] + [{'requested_downloads': [{'filepath': saved}]}])
        with mock.patch.dict(sys.modules, {'yt_dlp': fake}):
            result = videos_client.VideoSearch().download_video('https://youtu.be/x', tmp, 1, part=(0, 8))
        return result, seen

    def test_retried_with_other_players(self):
        (status, _, _), seen = self.run_with([CODE_8])
        self.assertEqual(status, 'success')
        self.assertIn('extractor_args', seen[1])

    def test_said_in_plain_words_when_it_keeps_refusing(self):
        (status, message, _), seen = self.run_with([CODE_8, CODE_8, CODE_8])
        self.assertEqual(status, 'fail')
        self.assertIn('refused the video stream', message)
        self.assertIn('tried again with other players', message)
        self.assertNotIn('code 8', message)

    def test_other_ffmpeg_codes_are_not_refusals(self):
        (status, message, _), seen = self.run_with(['ERROR: ffmpeg exited with code 1', CODE_8])
        self.assertEqual((status, len(seen)), ('fail', 1))
        self.assertIn('code 1', message)


class TestShortNames(support.SessionTest):

    def test_safe(self):
        self.assertEqual(file_names.safe('src'), 'src')
        self.assertEqual(file_names.safe('My clip [1].mp4'), 'My-clip-1')
        self.assertEqual(file_names.safe('../../etc/x'), 'etc-x')
        with self.assertRaises(ToolError):
            file_names.safe('!!!')

    def put(self, item, name, ready=False):
        folder = self.session.project_dir('videos')
        path = os.path.join(folder, name)
        open(path, 'wb').close()
        entry = {'type': 'video', 'id': item, 'file': path}
        if ready:
            entry['video_ready'] = path[:-4] + ' (2400px).jpg'
            open(entry['video_ready'], 'wb').close()
        self.session.add_to_manifest(entry)
        return path

    def test_files_renamed_in_order_and_the_manifest_follows(self):
        first = self.put('vid-a1', '2.OpenAI CEO on Where AI Takes Us Next [oXqDllZfe5g].mp4')
        second = self.put('img-a2', '3.Photo [x].jpg', ready=True)
        lines = ['vid-a1: saved %s - 8 seconds of the video' % first, 'img-a2: saved %s' % second,
                 'vid-a3: not saved again - this video is already in the project as /x.mp4']
        out = file_names.apply(lines, 'src', 'test')
        folder = os.path.dirname(first)
        self.assertEqual(out[0], 'vid-a1: saved %s - 8 seconds of the video' % os.path.join(folder, 'src.mp4'))
        self.assertEqual(out[1], 'img-a2: saved %s' % os.path.join(folder, 'src.jpg'))
        self.assertEqual(out[2], lines[2])
        self.assertTrue(os.path.isfile(os.path.join(folder, 'src (2400px).jpg')))
        files = {e['id']: e for e in self.manifest()}
        self.assertEqual(files['vid-a1']['file'], os.path.join(folder, 'src.mp4'))
        self.assertEqual(files['img-a2']['video_ready'], os.path.join(folder, 'src (2400px).jpg'))

    def test_a_name_in_use_gets_a_number(self):
        folder = self.session.project_dir('videos')
        open(os.path.join(folder, 'src.mp4'), 'wb').close()
        path = self.put('vid-b1', '4.Talk [abc].mp4')
        out = file_names.apply(['vid-b1: saved %s' % path], 'src', 'test')
        self.assertEqual(out, ['vid-b1: saved %s' % os.path.join(folder, 'src-2.mp4')])

    def test_the_tool_refuses_a_name_without_letters_before_any_work(self):
        with mock.patch.object(download.batch, 'download_items') as items:
            with self.assertRaises(ToolError):
                download.download(['vid-1'], name='***')
        items.assert_not_called()


class TestOlderXPost(unittest.TestCase):

    def test_only_a_profile_address_is_looked_up(self):
        self.assertEqual(post_lookup.profile_handle('https://x.com/elonmusk'), 'elonmusk')
        self.assertIsNone(post_lookup.profile_handle('https://x.com/elonmusk/status/1'))
        self.assertIsNone(post_lookup.profile_handle('https://www.reddit.com/r/x'))

    def test_query_holds_the_words_and_the_day(self):
        self.assertEqual(post_lookup.query('elonmusk', 'We are in the Singularity', '2026-12-14'),
                         'from:elonmusk "We are in the Singularity" since:2026-12-14 until:2026-12-15')
        self.assertEqual(post_lookup.query('nasa', None, 'yesterday'), 'from:nasa')

    def test_the_post_with_the_words_is_picked(self):
        posts = [{'url': 'u1', 'text': 'an ad', 'ad': True, 'published': '2026-12-14 06:20 UTC'},
                 {'url': 'u2', 'text': 'Something else', 'published': '2026-12-14 06:20 UTC'},
                 {'url': 'u3', 'text': 'We are in the Singularity!', 'published': '2026-12-14 06:20 UTC'}]
        self.assertEqual(post_lookup.pick(posts, 'we are in the singularity', None)['url'], 'u3')
        self.assertIsNone(post_lookup.pick(posts, 'we are in the singularity', '2026-12-13'))

    def test_find_through_the_signed_in_search(self):
        post = {'url': 'https://x.com/elonmusk/status/2132360079894528453', 'text': 'We are in the Singularity',
                'published': '2026-12-14 06:20 UTC'}
        with mock.patch.object(social_reading, 'read', return_value=([post], '')) as read:
            self.assertEqual(post_lookup.find('https://x.com/elonmusk', 'We are in the Singularity', None),
                             (post['url'], None))
        self.assertIn('from%3Aelonmusk', read.call_args[0][1])

    def test_not_signed_in_says_sign_in(self):
        with mock.patch.object(post_lookup.accounts_browsers, 'status', return_value={'signed_in': False}):
            self.assertFalse(post_lookup.possible('https://x.com/elonmusk', 'words', None))
            self.assertIn('sign_in("x")', post_lookup.hint('https://x.com/elonmusk'))


class TestPopupOverTheQuote(unittest.TestCase):

    def test_a_terms_notice_is_a_popup_to_hide(self):
        self.assertTrue(quote._plain_popup('Legal Terms and Privacy By continuing, you agree to our Terms of Service, '
                                           'which include arbitration and a class action waiver, and our Privacy '
                                           'Policy. CONTINUE'))

    def test_a_paywall_or_check_is_not(self):
        self.assertFalse(quote._plain_popup('Subscribe to continue reading. Already a subscriber? Log in'))
        self.assertFalse(quote._plain_popup('Verify you are human'))

    def test_the_reply_says_it_was_hidden_not_answered(self):
        line = metadata.tidy_line({'popup': 'Legal Terms and Privacy By continuing'})
        self.assertIn('hidden for the capture, not answered', line)


class TestAuthorAddress(unittest.TestCase):

    def test_a_name_from_the_author_page(self):
        self.assertEqual(metadata.author_from_address('https://www.latimes.com/people/ella-chakarian'), 'Ella Chakarian')
        self.assertEqual(metadata.author_from_address('https://example.com/2026/12/story'), '')

    def test_an_address_never_stands_as_the_author(self):
        fields = metadata.source_fields({'author': 'https://example.com/team'}, 'https://example.com/a')
        self.assertIn('author', fields)
        self.assertIsNone(fields['author'])
        fields = metadata.source_fields({'author': 'https://www.latimes.com/people/ella-chakarian'}, 'https://latimes.com/a')
        self.assertEqual(fields['author'], 'Ella Chakarian')


class TestRefusedInTheWindow(ModeTest):

    def setUp(self):
        ModeTest.setUp(self)
        self.addCleanup(setattr, self.session, 'waiting_check', None)
        self.addCleanup(setattr, self.session, 'browser', None)
        self.chrome = self.session.get_browser('https://openai.com/index/a', visible=True)
        self.chrome.current_url = 'https://openai.com/index/a'
        self.session.visible_sites.add('openai.com')
        for target, name, value in [(blocking, 'page_blocked_reason', 'the site denied access (HTTP 403)'),
                                    (blocking, 'login_overlay_shown', False),
                                    (self.session, 'captcha_shown', False)]:
            patcher = mock.patch.object(target, name, return_value=value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_a_plain_403_closes_the_window_and_says_use_another_source(self):
        with mock.patch.object(blocking, 'challenge_shown', return_value=False):
            message = str(self.session.needs_user('The site shows a check or refuses access.'))
        self.assertIn('another source', message)
        self.assertNotIn('in front', message)
        self.assertTrue(self.chrome.quit_called)
        self.assertNotIn('openai.com', self.session.visible_sites)

    def test_a_challenge_served_with_403_waits_for_the_user(self):
        with mock.patch.object(blocking, 'challenge_shown', return_value=True):
            message = str(self.session.needs_user('The site shows a check or refuses access.'))
        self.assertTrue(message.startswith('CAPTCHA shown: '))
        self.assertFalse(self.chrome.quit_called)


class TestReadArticleOfAPost(support.SessionTest):

    def test_a_post_result_is_read_from_its_own_address(self):
        from cuttings.mcp_server.tools import pages
        self.session.results['post-x1'] = {'id': 'post-x1', 'type': 'post', 'url': 'https://x.com/a/status/1'}
        with mock.patch.object(pages.browsing, 'open_page', side_effect=ToolError('stop here')) as opened:
            with self.assertRaises(ToolError):
                pages.read_article('post-x1')
        opened.assert_called_once_with('https://x.com/a/status/1', again=False)
        self.assertNotIn('link', self.session.results['post-x1'])
