"""Cases met in use: another app's icon taken for a company's, Commons' busy search read as "nothing",
a short since/until range refused, a page's posts on Facebook, pictures of an article page, X's bars over a long
post, a second load refused, menu pages, past-N-hours, an outlet filter, paywall-only stories, the hourly limit."""

import datetime
import json
import os
from unittest import mock

import pytest
from PIL import Image as PILImage

from mcp.server.mcpserver.exceptions import ToolError

pytest.importorskip('mcp')

from cuttings.browser import google_lane  # noqa: E402
from cuttings.mcp_server import (  # noqa: E402
    browsing, facebook_pages, logo_sources, page_media, refused_sites, site_search)
from cuttings.mcp_server.saving import batch  # noqa: E402
from cuttings.mcp_server.tools import commons, quote  # noqa: E402
from cuttings.media import logo_marks  # noqa: E402
from cuttings.research import wiki  # noqa: E402
from cuttings.search import google_params  # noqa: E402
from tests.support import SessionTest  # noqa: E402

BUSY = {'error': {'code': 'cirrussearch-too-busy-error', 'info': 'Search is currently too busy.'}}


class TestCommonsBusy(SessionTest):

    def test_a_busy_answer_is_tried_again(self):
        answers = [BUSY, BUSY, {'query': {'pages': {}}}]
        with mock.patch.object(browsing, 'fetch_json', side_effect=answers), mock.patch.object(commons.time, 'sleep'):
            self.assertEqual(commons.search_answer('iPhone', 'photo', 4), {'query': {'pages': {}}})

    def test_still_busy_is_said_not_nothing(self):
        with mock.patch.object(browsing, 'fetch_json', return_value=BUSY), mock.patch.object(commons.time, 'sleep'):
            with self.assertRaises(ToolError) as raised:
                commons.search_commons('iPhone')
        self.assertIn('too busy now', str(raised.exception))
        self.assertTrue(wiki.busy(BUSY))
        self.assertFalse(wiki.busy({'query': {}}))


class TestTimes(SessionTest):

    def test_a_date_range_passes(self):
        self.assertEqual(google_params.time_name('cdr:1,cd_min:12/23/2026,cd_max:12/23/2026'),
                         'cdr:1,cd_min:12/23/2026,cd_max:12/23/2026')

    def test_hours(self):
        for asked in ('past-12-hours', 'last 12 hours', '12h', '12 hrs'):
            self.assertEqual(google_params.time_name(asked), 'past-12-hours')
        self.assertEqual(google_params.time_tbs('past-12-hours'), 'qdr:h12')
        self.assertEqual(google_params.time_tbs('past-24-hours'), 'qdr:d')
        self.assertEqual(google_params.time_name('past-24-hours'), 'past-24-hours')
        with self.assertRaises(ValueError):
            google_params.time_name('past-72-hours')


class TestIcons(SessionTest):

    def apps(self, *results):
        return mock.patch.object(logo_sources, 'get', return_value=json.dumps({'results': list(results)}).encode())

    def test_another_sellers_app_is_not_the_company(self):
        with self.apps({'sellerName': 'The Intel Syndicate', 'trackName': 'Intel Syndicate',
                        'artworkUrl512': 'https://is1.example/a/512x512bb.jpg'}):
            self.assertIsNone(logo_sources.app_icon('Intel'))

    def test_another_product_of_the_company_is_not_its_mark(self):
        with self.apps({'sellerName': 'Apple', 'trackName': 'Pages', 'artworkUrl512': 'https://is1.example/p/512x512bb.jpg'}):
            self.assertIsNone(logo_sources.app_icon('Apple'))

    def test_its_own_app_of_its_name(self):
        with self.apps({'sellerName': 'ALTIBBI Limited', 'trackName': 'Altibbi - الطبي', 'userRatingCount': 9,
                        'artworkUrl512': 'https://is1.example/t/512x512bb.jpg'}):
            self.assertEqual(logo_sources.app_icon('Altibbi')[0], 'https://is1.example/t/1024x1024bb.png')

    def test_a_square_logo_is_its_own_mark(self):
        square = PILImage.new('RGBA', (200, 220), (0, 0, 0, 0))
        square.paste((0, 0, 0, 255), (20, 20, 180, 200))
        wide = PILImage.new('RGBA', (600, 120), (0, 0, 0, 0))
        wide.paste((0, 0, 0, 255), (10, 10, 590, 110))
        self.assertEqual(logo_marks.whole_mark(square), (20, 20, 180, 200))
        self.assertIsNone(logo_marks.whole_mark(wide))


class TestArticlePictures(SessionTest):

    def test_a_news_result_is_read_as_a_page_for_its_pictures(self):
        address = 'https://outlet.example/en/news/1/story'
        self.session.results['news-1'] = {'id': 'news-1', 'type': 'news', 'link': address}
        found = {'id': 'img-1', 'type': 'image', 'url': 'https://outlet.example/cover.webp'}
        with mock.patch.object(page_media, 'records', return_value=([found], '1 pictures found (1 on /)')) as read:
            ids = [address]
            batch._pages_opened(ids, 'pictures')
        self.assertEqual(ids, ['img-1'])
        read.assert_called_once_with(address, 'pictures')

    def test_a_page_refused_to_plain_requests_is_read_in_chrome(self):
        page = '<html><head><meta property="og:image" content="https://outlet.example/cover.jpg"></head></html>'
        with mock.patch.object(page_media, '_get', return_value=''), \
                mock.patch.object(page_media, '_in_browser', return_value=page):
            found, _, _ = page_media.find('https://outlet.example/a', page_media.READERS['pictures'], browser=True)
        self.assertIn('https://outlet.example/cover.jpg', [f['url'] for f in found])


class TestRefusalsByHost(SessionTest):

    def test_one_host_twice_and_cleared_by_a_read(self):
        refused_sites.remember('https://cotton.senate.gov/a', 'the site denied access (HTTP 403)')
        self.assertIsNone(refused_sites.known('https://cotton.senate.gov/b'))     # once is not "never"
        refused_sites.remember('https://cotton.senate.gov/c', 'the site denied access (HTTP 403)')
        self.assertTrue(refused_sites.known('https://cotton.senate.gov/b'))
        self.assertIsNone(refused_sites.known('https://banks.senate.gov/b'))     # another host
        refused_sites.forget('https://cotton.senate.gov/d')
        self.assertIsNone(refused_sites.known('https://cotton.senate.gov/b'))

    def test_a_story_only_behind_a_paywall(self):
        refused_sites.paywall('https://www.ft.com/content/1', 'Financial Times')
        self.assertEqual(refused_sites.paywalled({'source': 'Financial Times', 'link': 'https://www.google.com/goto?x'}), 'ft.com')
        self.assertIsNone(refused_sites.paywalled({'source': 'BBC', 'link': 'https://www.bbc.co.uk/a'}))


class TestPagesShownAlready(SessionTest):

    def test_the_open_page_is_used_for_the_quote(self):
        self.session.browser = mock.Mock(current_url='https://www.politico.com/news/a')
        with mock.patch.object(quote.blocking, 'page_blocked_reason', return_value=None):
            self.assertEqual(quote.shown_already('https://www.politico.com/news/a'), 'https://www.politico.com/news/a')
            self.assertIsNone(quote.shown_already('https://www.politico.com/news/b'))
        with mock.patch.object(quote.blocking, 'page_blocked_reason', return_value='the site denied access (HTTP 403)'):
            self.assertIsNone(quote.shown_already('https://www.politico.com/news/a'))

    def test_menus_are_no_article(self):
        self.assertTrue(browsing.menu_like("What's New\nNews & Notice\nPhoto News\nAbout KMCC\nOrganization"))
        self.assertFalse(browsing.menu_like('The commission said on Tuesday that the two companies must allow '
                                            'outside payments within six months, or face fines.\n' * 3))


class TestFacebookPages(SessionTest):

    def test_only_the_pages_own_posts(self):
        keep = facebook_pages.own('NASA', 'NASA - National Aeronautics and Space Administration')
        self.assertTrue(keep({'author_href': 'https://www.facebook.com/NASA?__cft__=x', 'author': 'NASA'}))
        self.assertFalse(keep({'author_href': 'https://www.facebook.com/spacefan', 'author': 'Space Fan'}))

    def test_album_names_glued_to_their_count(self):
        self.assertEqual(facebook_pages.album_name('Photos de couverture315 éléments'), ('Photos de couverture', 315))
        self.assertEqual(facebook_pages.album_name('Launch day\n24 items'), ('Launch day', 24))


class TestOutletAndLimit(SessionTest):

    def test_an_outlet_by_its_domain(self):
        self.assertEqual(site_search.host_of('www.aa.com.tr'), 'aa.com.tr')
        self.assertEqual(site_search.host_of('https://www.aa.com.tr/en'), 'aa.com.tr')

    def test_the_limit_says_who_used_it_and_when_it_ends(self):
        lane = google_lane.GoogleLane(os.path.join(self.tmp, '.lane'), spacing=0)
        now = datetime.datetime.now().isoformat(timespec='seconds')
        for tool, server in (('search_news', 1), ('search_news', 1), ('timeline', 2)):
            lane.log({'kind': 'search', 'tool': tool, 'server': server, 'time': now, 'pages': 1})
        self.assertIn('shared by 2 sessions: 2 search_news, 1 timeline', lane.cap_reason())
        paused = google_lane.GooglePaused(google_lane.time.time() + 600, lane.cap_reason())
        self.assertIn('(in 10 min)', paused.message())
