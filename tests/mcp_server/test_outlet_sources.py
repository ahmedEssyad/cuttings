"""Outlets read on their own sites (feed and archive, no Google), long timelines kept calm, and searches made
earlier the same day not sent again."""

import datetime
from unittest import mock

import pytest

pytest.importorskip('mcp')

from cuttings.mcp_server import links, outlet_sources, same_day, searches, site_search  # noqa: E402
from cuttings.mcp_server import timeline_search  # noqa: E402
from cuttings.mcp_server.tools import timeline  # noqa: E402
from tests import support  # noqa: E402

HOME = b'<html><head><link rel="alternate" type="application/rss+xml" href="/rss"></head></html>'
FEED = b'''<rss><channel><item><title>Electoral act: Senate passes amendment</title>
<link>https://news.example/electoral-act-senate</link><pubDate>Wed, 09 Dec 2026 10:00:00 GMT</pubDate></item>
<item><title>Football: Eagles win</title><link>https://news.example/eagles</link>
<pubDate>Wed, 09 Dec 2026 11:00:00 GMT</pubDate></item></channel></rss>'''
INDEX = b'''<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
<sitemap><loc>https://news.example/sitemap-2016.xml</loc></sitemap>
<sitemap><loc>https://news.example/sitemap-2026.xml</loc></sitemap></sitemapindex>'''
YEAR = b'''<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
<url><loc>https://news.example/2026/03/02/electoral-act-amendment-goes-to-the-house</loc></url>
<url><loc>https://news.example/2026/03/03/eagles-squad-named-for-the-cup</loc></url></urlset>'''
CODES = (b'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">' + b''.join(
    b'<url><loc>https://codes.example/node/4f9a2c81e%d</loc><lastmod>2026-01-02</lastmod></url>' % n for n in range(12))
    + b'</urlset>')


def site(pages):
    asked = []

    def get(address, timeout=12):
        asked.append(address)
        return pages.get(address, b'')
    return get, asked


electoral = [{'electoral'}]


class TestOutletSources(support.SessionTest):

    def setUp(self):
        support.SessionTest.setUp(self)
        for patcher in (mock.patch.object(outlet_sources, 'GAP', 0), mock.patch.object(links, 'look_up_links', return_value=None)):
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_feed_and_archive_by_year_matched_on_the_topic(self):
        get, asked = site({'https://news.example/': HOME, 'https://news.example/rss': FEED,
                           'https://news.example/robots.txt': b'Sitemap: https://news.example/sitemap.xml',
                           'https://news.example/sitemap.xml': INDEX,
                           'https://news.example/sitemap-2026.xml': YEAR})
        with mock.patch.object(outlet_sources, 'fetch', side_effect=get):
            records, line = outlet_sources.read('news.example', datetime.date(2026, 1, 1), datetime.date(2026, 12, 19), electoral)
        self.assertEqual([r['title'] for r in records], ['electoral act amendment goes to the house',   # oldest first
                                                         'Electoral act: Senate passes amendment'])
        self.assertEqual(records[0]['title_from'], 'address')
        self.assertEqual(records[0]['published'], '2026-03-02 00:00 UTC')
        self.assertTrue(all(r['id'].startswith('news-') and r['found_by'] for r in records))
        self.assertNotIn('https://news.example/sitemap-2016.xml', asked)        # a year outside the range is not read
        self.assertIn('feed 2 item(s)', line)
        self.assertIn('2 on the topic', line)

    def test_an_archive_of_codes_is_said_and_left(self):
        get, _ = site({'https://codes.example/robots.txt': b'Sitemap: https://codes.example/s.xml',
                       'https://codes.example/s.xml': CODES})
        with mock.patch.object(outlet_sources, 'fetch', side_effect=get):
            records, line = outlet_sources.read('codes.example', datetime.date(2026, 1, 1), datetime.date(2026, 12, 19), electoral)
        self.assertEqual(records, [])
        self.assertIn('no feed found', line)
        self.assertIn('carry no headline', line)

    def test_a_bot_check_instead_of_the_archive_is_said(self):
        get, _ = site({'https://cf.example/robots.txt': b'Sitemap: https://cf.example/sitemap_index.xml',
                       'https://cf.example/sitemap_index.xml': outlet_sources.REFUSED})
        with mock.patch.object(outlet_sources, 'fetch', side_effect=get):
            records, line = outlet_sources.read('cf.example', datetime.date(2026, 1, 1), datetime.date(2026, 12, 19), electoral)
        self.assertEqual(records, [])
        self.assertIn('refused to a plain request', line)


class TestCalmAndSameDay(support.SessionTest):

    def setUp(self):
        support.SessionTest.setUp(self)
        for patcher in (mock.patch.object(links, 'look_up_links', return_value=None),
                        mock.patch.object(outlet_sources, 'read', return_value=([], 'x.example: no feed found'))):
            patcher.start()
            self.addCleanup(patcher.stop)

    def news(self, title):
        record = {'type': 'news', 'title': title, 'source': 'Daily', 'published': '2025-05-01 00:00 UTC',
                  'link': 'https://daily.example/1', 'do_not_show': []}
        return record

    def test_a_search_made_today_is_not_sent_again(self):
        sent = []

        def records(topic, limit, time=None, **kwargs):
            sent.append(time)
            return [dict(self.news('Term limits debate %d' % len(sent)), id='news-s%d' % len(sent))]
        with mock.patch.object(searches, 'news_records', side_effect=records):
            first = timeline.timeline('term limits', since='2024', until='2025')
            again = timeline.timeline('term limits', since='2024', until='2025')
            fresh = timeline.timeline('term limits', since='2024', until='2025', fresh=True)
        self.assertEqual(len(sent), 4)                     # 2 periods, then none, then 2 again
        self.assertNotIn('not sent again', first)
        self.assertIn('2 search(es) made earlier today were not sent again', again)
        self.assertIn('Term limits debate 1', again)
        self.assertNotIn('not sent again', fresh)

    def test_a_long_job_waits_between_searches_and_reads_outlets_even_when_stopped(self):
        from mcp.server.mcpserver.exceptions import ToolError
        waits = []
        clock = [1000.0]
        with mock.patch.object(timeline_search.time, 'time', side_effect=lambda: clock[0]), \
                mock.patch.object(timeline_search.time, 'sleep', side_effect=lambda s: (waits.append(s), clock.__setitem__(0, clock[0] + s))), \
                mock.patch.object(searches, 'news_records', side_effect=[[], ToolError('CAPTCHA shown')]), \
                mock.patch.object(site_search, 'records', return_value=[]):
            periods = [(datetime.date(2024, 1, 1), datetime.date(2024, 12, 31)), (datetime.date(2025, 1, 1), datetime.date(2025, 12, 31))]
            result = timeline_search.run('t', ['t'], periods, [('x.example', 't')], 5, None, None, calm=15)
        self.assertAlmostEqual(sum(waits), 15)
        self.assertEqual(result['stopped'], 'CAPTCHA shown')
        self.assertEqual(result['outlets'], ['x.example: no feed found'])
        self.assertIsNone(same_day.get('news', ['t', '2025-01-01', '2025-12-31', 5, None, None]))
