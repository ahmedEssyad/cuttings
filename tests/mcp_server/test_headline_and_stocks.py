"""headline_card and stock_series."""

import json
import os
import shutil
import tempfile
import unittest
from unittest import mock

import pytest

from mcp.server.mcpserver.exceptions import ToolError

pytest.importorskip('mcp')

from cuttings.mcp_server import browsing, state  # noqa: E402
from cuttings.mcp_server.tools import manifest, stocks as tools_stocks  # noqa: E402
from cuttings.research import stocks  # noqa: E402
from tests.research import test_stocks  # noqa: E402


class ToolTest(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp)
        session = state.session
        saved = (session.projects, session.project)
        self.addCleanup(lambda: setattr(session, 'projects', saved[0]) or setattr(session, 'project', saved[1]))
        session.projects, session.project = self.tmp, 'test'

    def test_stock_series_saves_files_and_records_the_source(self):
        daily = test_stocks.chart([(test_stocks.OPEN + 23000, 111.5, 114.99, 92.72, 97.17, 829021793)])
        with mock.patch.object(browsing, 'fetch_json', side_effect=[test_stocks.chart(test_stocks.FIRST_DAY), daily]) as fetch:
            text, image = tools_stocks.stock_series('ANT', day='2026-11-19')
        self.assertIn('interval=1m', fetch.call_args_list[0][0][0])
        self.assertIn('interval=1d', fetch.call_args_list[1][0][0])
        self.assertIn('Official close 2026-11-19: 97.17 (the daily bar, with the closing auction; the last 1-minute '
                      'bar is 96.91)', text)
        self.assertIn('2026-11-19, 1-minute bars', text)
        self.assertIn('Day change 2026-11-19: no previous close (the first trading day on record); from the first '
                      'trade 111.50 to 97.17: -12.85%', text)
        self.assertIn('First 111.50 at 2026-11-19 11:48', text)
        self.assertIn('Left out: 1 bar(s) before the first trade', text)
        folder = os.path.join(self.tmp, 'test', 'data')
        self.assertEqual(sorted(os.listdir(folder)), ['ANT 2026-11-19 1-minute.csv', 'ANT 2026-11-19 1-minute.json',
                                                      'ANT 2026-11-19 1-minute.png'])
        with open(os.path.join(self.tmp, 'test', 'manifest.json')) as f:
            entry = json.load(f)[0]
        self.assertEqual((entry['type'], entry['site'], entry['source_url']), ('data', 'Yahoo Finance', 'https://finance.yahoo.com/quote/ANT'))
        self.assertIn('Yahoo Finance', manifest.credits('tiktok'))

    def test_older_days_fall_back_to_coarser_bars(self):
        replies = [Exception('HTTP Error 422: Unprocessable Entity'), test_stocks.chart(test_stocks.FIRST_DAY), Exception('no daily')]
        with mock.patch.object(browsing, 'fetch_json', side_effect=replies) as fetch:
            text = tools_stocks.stock_series('ANT', day='2026-11-19')[0]
        self.assertIn('interval=2m', fetch.call_args_list[1][0][0])
        self.assertIn('2-minute bars', text)
        self.assertNotIn('Official close', text)  # not found: not invented

    FOUND = {'quotes': [
        {'symbol': 'ANT', 'longname': 'Anthropic, PBC', 'exchDisp': 'NASDAQ', 'quoteType': 'EQUITY'},
        {'symbol': 'ANTO', 'longname': 'Direxion Daily Anthropic Bull 2X ETF', 'exchDisp': 'NASDAQ', 'quoteType': 'EQUITY'},
        {'symbol': 'ANTW', 'longname': 'Anthropic AI Lab Ecosystem ETF', 'exchDisp': 'NYSEArca', 'quoteType': 'ETF'}]}

    def test_a_company_name_is_read_as_its_ticker_and_said(self):
        day = test_stocks.chart(test_stocks.FIRST_DAY)
        for name, replies in (('Anthropic PBC', [self.FOUND, day, Exception('no daily')]),
                              ('anthropic', [Exception('HTTP Error 404: Not Found'), self.FOUND, day, Exception('no daily')])):
            with mock.patch.object(browsing, 'fetch_json', side_effect=replies) as fetch:
                text = tools_stocks.stock_series(name, day='2026-11-19')[0]
            self.assertIn('/chart/ANT?', fetch.call_args_list[-2][0][0])
            self.assertTrue(text.startswith('%r read as ANT (Anthropic, PBC, NASDAQ). Not it? Other matches:\n'
                                            'ANTO  Direxion Daily Anthropic Bull 2X ETF (NASDAQ, EQUITY)' % name), text)
            self.assertIn('First 111.50 at 2026-11-19 11:48', text)

    def test_a_name_that_is_no_one_company_lists_the_matches(self):
        funds = {'quotes': self.FOUND['quotes'][1:]}
        with mock.patch.object(browsing, 'fetch_json', return_value=funds):
            with self.assertRaises(ToolError) as raised:
                tools_stocks.stock_series('Anthropic PBC')
        self.assertIn('call again with one:\nANTO  Direxion Daily Anthropic Bull 2X ETF (NASDAQ, EQUITY)', str(raised.exception))
        with mock.patch.object(browsing, 'fetch_json', return_value={'quotes': []}):
            with self.assertRaisesRegex(ToolError, 'no company or ticker matches'):
                tools_stocks.stock_series('Zzyzx Unknown')

    def test_the_company_itself_not_the_funds_built_on_it(self):
        found = stocks.matches(self.FOUND)
        self.assertEqual([one[0] for one in stocks.the_company(found, 'anthropic')], ['ANT'])
        self.assertEqual([one[0] for one in stocks.the_company(found, 'Anthropic, PBC')], ['ANT'])
        self.assertEqual(stocks.the_company(found, 'Anthropic AI'), [])
        self.assertEqual(stocks.the_company(found, 'Inc'), [])
        apple = [('AAPL', 'Apple Inc.', 'NASDAQ', 'EQUITY'), ('APLE', 'Apple Hospitality REIT, Inc.', 'NYSE', 'EQUITY')]
        self.assertEqual(stocks.the_company(apple, 'Apple'), apple[:1])
        long_name = 'LVMH Moët Hennessy - Louis Vuitton, Société Européenne'
        listings = [('MC.PA', long_name, 'Paris', 'EQUITY'), ('LVMUY', long_name, 'OTC Markets', 'EQUITY')]
        self.assertEqual(stocks.the_company(listings, 'LVMH')[0][0], 'MC.PA')       # one company's listings
        self.assertEqual(stocks.the_company(listings + apple, 'LVMH'), [])
        self.assertEqual(stocks.the_company(apple, 'App'), [])

    def test_a_month_of_bars_names_each_sample_and_one_previous_close(self):
        rows = [(test_stocks.OPEN + 1800 * n, 100.0 + n, 101.0 + n, 99.0 + n, 100.5 + n, 1000) for n in range(4)]
        month = test_stocks.chart(rows)
        month['chart']['result'][0]['meta']['chartPreviousClose'] = 98.0
        with mock.patch.object(browsing, 'fetch_json', side_effect=[month, Exception('no daily')]):
            text = tools_stocks.stock_series('ANT', range='1m')[0]
        self.assertIn('Close before the chart starts: 98.00', text)
        self.assertNotIn('Previous close:', text)
        self.assertIn('19 Nov 09:37 100.50, 19 Nov 10:07 101.50', text)
        month['chart']['result'][0]['meta']['firstTradeDate'] = test_stocks.OPEN      # listed inside the chart
        with mock.patch.object(browsing, 'fetch_json', side_effect=[month, Exception('no daily')]):
            self.assertNotIn('Close before the chart starts', tools_stocks.stock_series('ANT', range='1m')[0])

    def test_bad_requests(self):
        for kwargs in ({'ticker': 'NVDA', 'range': '2w'}, {'ticker': 'NVDA', 'day': '19/11/2026'},
                       {'ticker': 'NVDA', 'day': '2999-01-01'}, {'ticker': 'NVDA', 'interval': '7m'}, {'ticker': ''}):
            with self.assertRaises(ToolError):
                tools_stocks.stock_series(**kwargs)
