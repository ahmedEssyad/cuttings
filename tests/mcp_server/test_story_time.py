"""Time in research: search_news for a period, the timeline period by period, find_stories' first report,
articles kept in the project with the dates and quotes their text gives."""

import datetime
from unittest import mock

import pytest

from mcp.server.mcpserver.exceptions import ToolError

pytest.importorskip('mcp')
pytest.importorskip('PIL')

from cuttings.mcp_server import article_store, links, news_periods, searches  # noqa: E402
from cuttings.mcp_server.tools import pages, search, timeline  # noqa: E402
from cuttings.research import text_dates  # noqa: E402
from cuttings.search.news import client as news_client  # noqa: E402
from tests import support  # noqa: E402


def news(n, published, title=None, source='Cridem'):
    return {'id': 'news-t%d' % n, 'type': 'news', 'title': title or 'Mandat story %d' % n, 'source': source,
            'published': published, 'link': 'https://example.com/%d' % n, 'do_not_show': []}


class TestPeriodSearch(support.SessionTest):

    def setUp(self):
        support.SessionTest.setUp(self)
        for name, value in [('look_up_links', None)]:
            patcher = mock.patch.object(links, name, return_value=value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_google_date_range(self):
        url = news_client.NewsSearch().build_search_url(
            'mandat', time_filter=news_client.date_range(datetime.date(2018, 7, 1), datetime.date(2018, 7, 31)))
        self.assertIn('&tbs=cdr:1,cd_min:7/1/2018,cd_max:7/31/2018', url)

    def test_since_until_searches_that_period_oldest_first(self):
        found = [news(1, '2018-07-23 07:00 UTC'), news(2, '2018-07-01 07:00 UTC')]
        with mock.patch.object(searches, 'news_records', return_value=found) as asked:
            reply = search.search_news('mandat', since='2018-07', until='2018-07')
        self.assertEqual(asked.call_args[0][3], 'cdr:1,cd_min:7/1/2018,cd_max:7/31/2018')
        self.assertIn('published 2018-07-01 to 2018-07-31, oldest first', reply)
        self.assertLess(reply.index('news-t2'), reply.index('news-t1'))

    def test_time_and_since_together_are_refused(self):
        with self.assertRaises(ToolError):
            search.search_news('mandat', time='past-week', since='2018')

    def test_a_search_mixing_years_says_so(self):
        found = [news(1, '2026-12-01 07:00 UTC'), news(2, '2016-10-03 07:00 UTC')]
        with mock.patch.object(searches, 'news_records', return_value=found):
            reply = search.search_news('mandat')
        self.assertIn('Published: 2016 (1), 2026 (1) - more than one year', reply)

    def test_until_never_after_today(self):
        first, last, _ = news_periods.period('2026', '2030', today=datetime.date(2026, 12, 19))
        self.assertEqual((first, last), (datetime.date(2026, 1, 1), datetime.date(2026, 12, 19)))


class TestTimeline(support.SessionTest):

    def setUp(self):
        support.SessionTest.setUp(self)
        patcher = mock.patch.object(links, 'look_up_links', return_value=None)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_period_by_period_with_gaps_and_no_repeats(self):
        answers = {2016: [news(1, '2016-10-20 07:00 UTC'), news(2, '2016-10-03 07:00 UTC')], 2017: [],
                   2018: [news(3, '2018-07-01 07:00 UTC'), news(4, '2016-10-03 07:00 UTC', title='Mandat story 2')]}

        def records(topic, limit, time=None, **kwargs):
            year = int(time.split('cd_min:')[1].split(',')[0].split('/')[2])
            return answers[year]
        with mock.patch.object(searches, 'news_records', side_effect=records) as asked:
            reply = timeline.timeline('mandat', since='2016', until='2018')
        self.assertEqual(asked.call_count, 3)
        self.assertIn('== 2016: 2 article(s)', reply)
        self.assertIn('== 2017: nothing found', reply)
        self.assertIn('== 2018: 1 article(s)', reply)       # Story 2 again: not listed twice
        self.assertLess(reply.index('news-t2'), reply.index('news-t1'))

    def test_a_refused_search_keeps_what_was_found(self):
        def records(topic, limit, time=None, **kwargs):
            if '2017' in time:
                raise ToolError('CAPTCHA shown')
            return [news(1, '2016-10-20 07:00 UTC')]
        with mock.patch.object(searches, 'news_records', side_effect=records):
            reply = timeline.timeline('mandat', since='2016', until='2018')
        self.assertIn('== 2016: 1 article(s)', reply)
        self.assertIn('== 2018: not searched (stopped)', reply)
        self.assertIn('Stopped: CAPTCHA shown', reply)

    def test_since_is_needed(self):
        with self.assertRaises(ToolError):
            timeline.timeline('mandat')


class TestKeptArticles(support.SessionTest):

    def test_a_kept_article_is_read_again_with_its_dates_and_quotes(self):
        text = ('Le ministre a déclaré le 1er juillet 2018 : « Le troisième mandat est une réclamation populaire » '
                'devant la presse. ' * 3)
        fields = {'url': 'https://cridem.org/a', 'published': '2018-07-07', 'title': 'Mandat', 'date_note': None}
        article_store.save(['https://cridem.org/a?utm=x', 'https://cridem.org/a'], 'Title: Mandat\nDate: 2018-07-07',
                           text, fields)
        self.assertEqual(article_store.load('https://cridem.org/a?utm=x')[1], text)
        with mock.patch.object(pages.browsing, 'open_page', side_effect=AssertionError('no page load')):
            reply = pages.read_article('https://cridem.org/a?utm=x')
        self.assertIn('the copy kept in the project', reply)
        self.assertIn('- 2018-07-01 (x3): Le ministre', reply)
        self.assertIn('«Le troisième mandat est une réclamation populaire»', reply)
        # the dates and quotes are web text: inside the untrusted markers
        self.assertLess(reply.index('Dates and quotes in the article from the web'), reply.index('- 2018-07-01'))

    def test_dates_from_the_planet_are_not_months(self):
        self.assertEqual([d['date'] for d in text_dates.dates_in("NASA's Mars 2020 rover", None)], ['2020'])


class TestLookupThatChromeDropped(support.SessionTest):

    def test_a_chrome_error_during_a_lookup_is_not_reached_not_an_internal_error(self):
        from selenium.common.exceptions import TimeoutException
        google = mock.Mock(captcha_solved=lambda: None, thread_lock=mock.MagicMock())
        google.resolve.side_effect = TimeoutException('Timed out receiving message from renderer')
        with mock.patch.object(self.session, 'google', google):
            real, why = links.google_link('https://www.google.com/goto?url=abc')
        self.assertEqual((real, why), ('https://www.google.com/goto?url=abc', 'the lookup did not reach the destination'))


class TestTimelineTopic(support.SessionTest):

    def test_off_topic_headlines_in_a_quiet_period_are_marked(self):
        def records(topic, limit, time=None, **kwargs):
            year = int(time.split('cd_min:')[1].split(',')[0].split('/')[2])
            return {2016: [news(1, '2016-10-07 07:00 UTC', title='المأمورية الثالثة في موريتانيا تهيمن على الحوار')],
                    2022: [news(2, '2022-05-15 07:00 UTC', title='ولد الغزواني يلتقي ماكرون في أبوظبي')]}.get(year, [])
        with mock.patch.object(links, 'look_up_links', return_value=None), \
                mock.patch.object(searches, 'news_records', side_effect=records):
            reply = timeline.timeline('المأمورية الثالثة موريتانيا', since='2016', until='2025')
        self.assertIn('== 2016-2017: 1 article(s)\n', reply)
        self.assertIn('== 2022-2023: 1 headline(s), none naming the topic - a quiet period', reply)
        self.assertNotIn('ماكرون', reply)                       # counted, not listed
        self.assertIn('1 headline(s) naming none of the wordings were left out', reply)


class TestWordingsAndOutlets(support.SessionTest):

    def setUp(self):
        from cuttings.mcp_server import outlet_sources
        support.SessionTest.setUp(self)
        for patcher in (mock.patch.object(links, 'look_up_links', return_value=None),
                        mock.patch.object(outlet_sources, 'read', return_value=([], 'read'))):
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_plan_keeps_within_the_caps_and_every_outlet(self):
        from cuttings.mcp_server import timeline_search
        wordings, periods, site_runs = timeline_search.plan(
            'a', ['b', 'c', 'd'], ['aqlame.com', 'alakhbar.info', 'cridem.org', 'chezvlane.com'],
            datetime.date(2016, 1, 1), datetime.date(2026, 12, 19))
        self.assertEqual(len(wordings) * len(periods), 16)      # 4 periods x 4 wordings
        self.assertEqual(len(site_runs), 12)
        self.assertEqual(set(s for s, _ in site_runs), {'aqlame.com', 'alakhbar.info', 'cridem.org', 'chezvlane.com'})

    def test_one_column_listed_twice_is_one(self):
        from cuttings.mcp_server import timeline_search
        self.assertEqual(timeline_search.title_key('قذف المُحصَّنات وضرورة القفل الخامس | أقلام'),
                         timeline_search.title_key('قذف المحَصَّنات وضرورة القفل الخامس | الأخبار: أول وكالة أنباء ...'))
        self.assertEqual(timeline_search.title_key('المادة 99 من الدستور من السعي إلى تحصين المأموريات إلى سلب ...'),
                         timeline_search.title_key('المادة 99 من الدستور من السعي إلى تحصين المأموريات إلى سلب السيادة الشعبية'))

    def test_the_arabic_article_does_not_hide_a_word(self):
        from cuttings.research import story_angles, topic_match
        self.assertTrue(topic_match.on_topic(story_angles.key_words('المواد المحصنة'),
                                                 '"مواد الدستور المحصنة" تثير خلافا في أولى جلسة الحوار'))
        self.assertFalse(topic_match.on_topic(story_angles.key_words('المواد المحصنة'),
                                                  'كيف أصاب صاروخ إيراني ملجأ إسرائيليا محصنا؟'))

    def test_outlets_searched_and_put_in_their_period(self):
        from cuttings.mcp_server import site_search
        site = news(9, '2026-02-10 00:00 UTC', title='قذف المحصنات وضرورة القفل الخامس | أقلام', source='aqlame')
        site.update(found_by='web search site:aqlame.com', site='aqlame.com')
        twin = news(10, '2026-02-10 00:00 UTC', title='قذف المحصنات وضرورة القفل الخامس | الأخبار', source='alakhbar')
        twin.update(found_by='web search site:alakhbar.info', site='alakhbar.info')
        with mock.patch.object(searches, 'news_records', return_value=[]), \
                mock.patch.object(site_search, 'records', side_effect=[[site], [twin]]) as sites:
            reply = timeline.timeline('المأمورية الثالثة', since='2025', until='2026', sites=['aqlame.com', 'www.alakhbar.info'])
        self.assertEqual([c[0][1] for c in sites.call_args_list], ['aqlame.com', 'alakhbar.info'])
        self.assertIn('== 2026: 1 article(s)', reply)
        self.assertIn('[web search site:aqlame.com]  [also on alakhbar.info]', reply)

    def test_many_searches_go_to_the_background(self):
        from cuttings.mcp_server import jobs
        with mock.patch.object(jobs, 'start_job', return_value=mock.Mock(id='job-t1')) as started:
            reply = timeline.timeline('a', since='2016', also=['b', 'c'], sites=['x.com'])
        self.assertIn('Started job-t1', reply)
        started.assert_called_once()
