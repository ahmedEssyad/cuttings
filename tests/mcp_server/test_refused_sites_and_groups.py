"""Cases met in use: a site that refuses is remembered and skipped, find_stories groups
by what headlines say beyond the topic searched, a page's date is the one it states (not a cache stamp),
official_media on a result without a query, Google links of outlets whose site Wikidata does not know, and a cookie
notice kept in the page read as the article. (A check on one site waiting alone: test_waiting_checks.)"""

import datetime
import json
import os
from unittest import mock

import pytest

from mcp.server.mcpserver.exceptions import ToolError

pytest.importorskip('mcp')

from cuttings.mcp_server import (  # noqa: E402
    article_routes, article_store, browsing, current_people, page_dates, refused_sites, same_story)
from cuttings.mcp_server.tools import official, pages, search  # noqa: E402
from cuttings.research import publisher_feeds, story_angles  # noqa: E402
from tests.research import test_evidence  # noqa: E402
from tests.support import SessionTest  # noqa: E402


class TestRefusedSites(SessionTest):

    def test_a_refusal_is_remembered_for_a_week(self):
        refused_sites.remember('https://www.reuters.com/world/a', 'the site denied access (HTTP 401)')
        refused_sites.add_outlet('https://www.reuters.com/world/a', 'Reuters')
        site, entry = refused_sites.known('https://www.reuters.com/other')
        self.assertEqual((site, entry['reason']), ('reuters.com', 'the site denied access (HTTP 401)'))
        self.assertTrue(refused_sites.of_record({'link': 'https://www.google.com/goto?url=x', 'source': 'Reuters'}))
        later = datetime.date.today() + datetime.timedelta(days=refused_sites.DAYS + 1)
        self.assertIsNone(refused_sites.known('https://www.reuters.com/other', today=later))
        self.assertIsNone(refused_sites.known('https://www.bbc.co.uk/news'))

    def test_open_page_skips_it_unless_asked_again(self):
        refused_sites.remember('https://arcticstartup.com/a', 'the site denied access (HTTP 403)')
        refused_sites.remember('https://arcticstartup.com/a', 'the site denied access (HTTP 403)')
        with self.assertRaises(ToolError) as raised:
            browsing.open_page('https://arcticstartup.com/b')
        self.assertTrue(same_story.refused(str(raised.exception)))
        self.assertIn('Skipped: arcticstartup.com refused the tool 2 times', str(raised.exception))

    def test_read_article_reads_another_outlet_instead(self):
        refused_sites.remember('https://www.reuters.com/a', 'the site denied access (HTTP 401)')
        refused_sites.remember('https://www.reuters.com/a', 'the site denied access (HTTP 401)')
        self.session.results.update({
            'news-1': {'id': 'news-1', 'type': 'news', 'link': 'https://www.reuters.com/a', 'source': 'Reuters',
                       'title': 'Storm Boris floods Vienna as Danube rises', 'story_group': ['news-1', 'news-2']},
            'news-2': {'id': 'news-2', 'type': 'news', 'link': 'https://www.bbc.co.uk/b', 'source': 'BBC',
                       'title': 'Danube floods Vienna: Storm Boris toll rises', 'story_group': ['news-1', 'news-2']}})
        original = pages._read

        def fake_read(article, part, cookies, fresh):
            if article == 'news-1':
                return original(article, part, cookies, fresh)     # skipped before any page is opened
            return 'Title: x\nStatus: ok\nthe text'
        with mock.patch.object(browsing, 'open_page', side_effect=AssertionError('no page is opened for it')), \
                mock.patch.object(pages, '_read', side_effect=fake_read):
            text = pages.read_article('news-1')
        self.assertIn('Read instead: the same story from BBC (news-2)', text)

    def test_another_outlet_that_refused_before_is_not_offered(self):
        refused_sites.remember('https://www.cnbc.com/x', 'the site is rate limiting (HTTP 429)')
        refused_sites.remember('https://www.cnbc.com/x', 'the site is rate limiting (HTTP 429)')
        record = {'id': 'news-1', 'type': 'news', 'source': 'Reuters', 'title': 'Storm Boris floods Vienna as Danube rises',
                  'story_group': ['news-1', 'news-2', 'news-3']}
        self.session.results.update({'news-1': record,
                                     'news-2': {'id': 'news-2', 'type': 'news', 'source': 'CNBC', 'link': 'https://www.cnbc.com/b',
                                                'title': 'Storm Boris floods Vienna'},
                                     'news-3': {'id': 'news-3', 'type': 'news', 'source': 'AP', 'link': 'https://apnews.com/c',
                                                'title': 'Vienna floods as Storm Boris hits'}})
        self.assertEqual([r['id'] for r in same_story.others(record)], ['news-3'])


class TestStoryGroups(SessionTest):
    """Two cases met in use, with their headlines."""

    def test_the_topic_searched_never_joins_two_headlines(self):
        records = [
            {'title': 'علوم وتقنيات / محافظ الطائف يشهد انطلاق منتدى الطائف للذكاء الاصطناعي ومبادرة لتدريب 10 آلاف مستفيد'},
            {'title': '"بارتكس إيه آي" للذكاء الاصطناعي تستحوذ على منصة "الطبي" الأردنية'},
            {'title': 'قل «لا» للذكاء الاصطناعي... 3 مرات'}]
        groups = story_angles.group_stories(records, topic='تقنية ذكاء اصطناعي')
        self.assertEqual([len(g['records']) for g in groups], [1, 1, 1])

    def test_another_bill_of_the_same_house_is_another_story(self):
        records = [{'title': "AI chip export control bills up for House vote in Nvidia scandal's wake"},
                   {'title': 'Bipartisan House Lawmakers Release Discussion Draft of the SAFE AI Act'},
                   {'title': 'US Senate approves tougher restrictions on AI chip exports to China'},
                   {'title': 'AI chip export controls pass U.S. Senate in measure aimed at China'}]
        groups = story_angles.group_stories(records, topic='technology AI')
        together = [sorted(r['title'][:12] for r in g['records']) for g in groups if len(g['records']) > 1]
        self.assertEqual(together, [['AI chip expo', 'US Senate ap']])

    def test_no_chains(self):
        # B is like A, C like B only: C does not join through B
        records = [{'title': 'Storm Boris floods Vienna'}, {'title': 'Vienna floods: Danube record'},
                   {'title': 'Danube record for barge traffic'}]
        groups = story_angles.group_stories(records)
        self.assertNotIn(3, [len(g['records']) for g in groups])

    def test_a_stand_in_must_be_close_to_the_refused_headline_itself(self):
        record = {'id': 'news-1', 'type': 'news', 'source': 'A', 'story_topic': 'technology AI',
                  'title': 'OpenAI opens its internal models to select companies', 'story_group': ['news-1', 'news-2']}
        self.session.results.update({'news-1': record, 'news-2': {
            'id': 'news-2', 'type': 'news', 'source': 'B', 'title': 'OpenAI stops an AI agents test after a virtual wedding'}})
        self.assertEqual(same_story.others(record), [])


class TestPageDates(SessionTest):
    CACHED = '<html><body><p>The statement.</p></body></html><!-- Page cached by LiteSpeed Cache on 2026-12-21 18:39:41 -->'

    def test_a_cache_stamp_is_not_the_article_date(self):
        dated, note = page_dates.article_date(self.CACHED, 'https://outlet.example/a', '2026-12-21')
        self.assertIsNone(dated)
        self.assertIn('DATE UNKNOWN', note)

    def test_the_wordpress_record_of_the_post(self):
        html = self.CACHED.replace('<html>', "<html><head><link rel='shortlink' href='https://mithak.com/?p=4506' /></head>")
        asked = []

        def fetch(address):
            asked.append(address)
            return json.dumps({'date': '2019-01-15T13:53:48'})
        dated, note = page_dates.article_date(html, 'https://mithak.com/a/', '2026-12-21', fetch=fetch)
        self.assertEqual(dated, '2019-01-15')
        self.assertEqual(asked, ['https://mithak.com/wp-json/wp/v2/posts/4506?_fields=date,link'])
        self.assertIn("site's own record", note)

    def test_a_date_the_page_states_is_taken(self):
        html = '<html><head><meta property="article:published_time" content="2026-12-11T08:00:00Z"></head><body></body></html>'
        self.assertEqual(page_dates.article_date(html, 'https://outlet.example/a', '2026-12-21'), ('2026-12-11', ''))


    def test_a_copy_kept_before_dates_were_checked_is_read_again(self):
        article_store.save(['https://mithak.com/a/'], 'Title: x\nDate: 2026-12-21', 'The statement. ' * 30,
                           {'url': 'https://mithak.com/a/', 'published': '2026-12-21'})
        with mock.patch.object(pages.browsing, 'open_page', side_effect=ToolError('opened again')):
            with self.assertRaises(ToolError) as raised:
                pages.read_article('https://mithak.com/a/')
        self.assertIn('opened again', str(raised.exception))


class TestOfficialMediaWithoutAQuery(SessionTest):

    def test_a_result_of_another_search_with_no_query_is_passed_over(self):
        with open(os.path.join(self.session.project_dir(), 'profile.json'), 'w') as f:
            json.dump({'entities': [test_evidence.INTEL]}, f)
        self.session.results['img-0'] = {'id': 'img-0', 'type': 'image', 'url': 'https://x.example/a.jpg', 'query': None}

        def fake_search(query, limit=12):
            return ['0 images for %r' % query]
        with mock.patch.object(search, 'search_images', side_effect=fake_search), \
                mock.patch.object(current_people, 'current_people', return_value=[]):
            self.assertTrue(official.official_media('Intel')[0])


class TestOutletsWithoutWikidata(SessionTest):

    def test_the_site_comes_from_the_outlets_other_results(self):
        self.session.results.update({
            'news-1': {'id': 'news-1', 'type': 'news', 'source': 'TechCabal', 'link': 'https://www.google.com/goto?url=1'},
            'news-2': {'id': 'news-2', 'type': 'news', 'source': 'TechCabal', 'link': 'https://techcabal.com/2026/12/21/a/'}})
        article_routes._sites.pop('TechCabal', None)
        self.addCleanup(article_routes._sites.pop, 'TechCabal', None)
        self.assertEqual(article_routes.outlet_site('TechCabal'), 'https://techcabal.com/')

    def test_a_headline_worded_otherwise_than_the_feed(self):
        listed = [('The money, exits and rules that will test African tech in 2027',
                   'https://techcabal.com/2026/12/21/africa-tech-acquisition-wave-in-2027/'),
                  ('The Next Wave: African tech ran out of excuses in 2026', 'https://techcabal.com/2026/12/20/excuses/'),
                  ('Omni acquires Nigerian startup Pika Insights to unlock data from informal retailers',
                   'https://techcabal.com/2026/12/21/omni-acquires-lagos-based-pika-insights/')]
        self.assertEqual(publisher_feeds.match("African tech's acquisition wave heads for a cash test in 202...", listed),
                         'https://techcabal.com/2026/12/21/africa-tech-acquisition-wave-in-2027/')
        self.assertEqual(publisher_feeds.match('Omni acquires Pika Insights to expand its retail data business', listed),
                         'https://techcabal.com/2026/12/21/omni-acquires-lagos-based-pika-insights/')
        self.assertIsNone(publisher_feeds.match('Kenya Airways adds a new route to Lagos this festive season', listed))


class TestConsentPanels(SessionTest):

    def test_the_article_is_read_from_a_copy_without_them(self):
        browser = mock.Mock(page_source='<html>with the notice</html>')
        browser.execute_script.return_value = '<!DOCTYPE html><html>without</html>'
        self.assertEqual(browsing.article_html(browser), '<!DOCTYPE html><html>without</html>')
        self.assertIn('#onetrust-consent-sdk', browser.execute_script.call_args[0][1])
