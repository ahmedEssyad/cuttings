"""Prices from Yahoo charts: day changes, the first trade."""

import datetime
import unittest

import pytest

pytest.importorskip('mcp')

from cuttings.research import stocks  # noqa: E402


DAY = datetime.date(2026, 11, 19)
OPEN = 1795099020  # 2026-11-19 09:37 New York (UTC-5)


def chart(rows, offset=-18000, symbol='ANT'):
    """A Yahoo chart reply with rows (time, open, high, low, close, volume)."""
    return {'chart': {'error': None, 'result': [{
        'meta': {'symbol': symbol, 'currency': 'USD', 'exchangeName': 'NMS', 'fullExchangeName': 'NasdaqGS',
                 'exchangeTimezoneName': 'America/New_York', 'gmtoffset': offset, 'longName': 'Anthropic, PBC'},
        'timestamp': [r[0] for r in rows],
        'indicators': {'quote': [{key: [r[i] for r in rows] for i, key in
                                  enumerate(('open', 'high', 'low', 'close', 'volume'), 1)}]}}]}}


FIRST_DAY = [(OPEN, 83.0, 83.0, 83.0, 83.0, 0),                       # offering price, no trade
             (OPEN + 7860, 111.5, 112.5, 110.0, 111.13, 140269027),     # 11:48 first trade
             (OPEN + 7920, 111.2, 114.99, 110.1, 111.68, 20408729),
             (OPEN + 7980, None, None, None, None, None),               # a gap
             (OPEN + 22920, 96.5, 97.0, 96.4, 96.91, 3000000),          # 15:59
             (OPEN + 90000, 90.0, 90.0, 90.0, 90.0, 100)]               # next day: left out


class TestStocks(unittest.TestCase):

    def test_day_filter_gaps_and_the_bar_before_trading(self):
        meta, rows = stocks.parse_chart(chart(FIRST_DAY), DAY)
        self.assertEqual(len(rows), 4)  # no empty bar, nothing from the next day
        rows, untraded = stocks.drop_untraded_start(rows, '1m')
        self.assertEqual(([r[4] for r in untraded], rows[0][4]), ([83.0], 111.13))
        info = stocks.summary(meta, rows)
        self.assertEqual((info['first_time'], info['open'], info['high'], info['high_time'], info['close']),
                         ('2026-11-19 11:48', 111.5, 114.99, '2026-11-19 11:49', 96.91))
        self.assertEqual(info['change_pct'], -13.09)  # (96.91 - 111.5) / 111.5
        # daily bars keep everything (a quiet day is still a price)
        self.assertEqual(stocks.drop_untraded_start(rows, '1d')[1], [])

    def test_times_follow_the_exchanges_clock_changes(self):
        # 30 Oct 2026 13:30 UTC is 09:30 in New York (EDT, before the clocks changed on 1 Nov), although
        # Yahoo's gmtoffset is today's -5 h: that gave 08:30
        meta = {'exchangeTimezoneName': 'America/New_York', 'gmtoffset': -18000}
        stamp = int(datetime.datetime(2026, 10, 30, 13, 30, tzinfo=datetime.timezone.utc).timestamp())
        self.assertEqual(stocks.local_time(stamp, meta).strftime('%H:%M'), '09:30')
        after = int(datetime.datetime(2026, 11, 19, 14, 30, tzinfo=datetime.timezone.utc).timestamp())
        self.assertEqual(stocks.local_time(after, meta).strftime('%H:%M'), '09:30')
        self.assertEqual(stocks.RANGE_NAMES['1m'], '1 month')

    def test_day_change_against_the_previous_trading_day(self):
        day = datetime.date(2026, 11, 24)
        bars = [(int(datetime.datetime(2026, 11, d, 14, 30, tzinfo=datetime.timezone.utc).timestamp()), 1, 1, 1, close, 100)
                for d, close in ((20, 125.53), (23, 165.05), (24, 152.94))]   # 21-22 Nov: a weekend
        data = chart(bars, symbol='NVDA')
        data['chart']['result'][0]['meta']['currentTradingPeriod'] = {'regular': {
            'start': int(datetime.datetime(2026, 11, 24, 14, 30, tzinfo=datetime.timezone.utc).timestamp()),
            'end': int(datetime.datetime(2026, 11, 24, 21, 0, tzinfo=datetime.timezone.utc).timestamp())}}
        after_close = datetime.datetime(2026, 11, 24, 22, 0, tzinfo=datetime.timezone.utc).timestamp()
        change = stocks.day_change(data, day, now=after_close)
        self.assertEqual((change['previous_date'], change['previous_close'], change['final']),
                         (datetime.date(2026, 11, 23), 165.05, True))
        self.assertAlmostEqual(change['change'], -12.11, places=2)
        self.assertEqual(change['change_pct'], -7.34)
        during = datetime.datetime(2026, 11, 24, 17, 0, tzinfo=datetime.timezone.utc).timestamp()
        self.assertFalse(stocks.day_change(data, day, now=during)['final'])       # market still open
        monday = stocks.day_change(data, datetime.date(2026, 11, 23), now=after_close)
        self.assertEqual(monday['previous_date'], datetime.date(2026, 11, 20))     # Friday, not Sunday
        self.assertIsNone(stocks.day_change(data, datetime.date(2026, 11, 22)))  # no bar that day

    def test_errors_and_urls(self):
        with self.assertRaises(stocks.NoData):
            stocks.parse_chart({'chart': {'error': {'description': 'No data found, symbol may be delisted'}}})
        url = stocks.chart_url('ant', None, '1m', DAY)
        self.assertIn('/chart/ANT?', url)
        self.assertIn('interval=1m', url)
        self.assertIn('period1=', url)
        self.assertIn('range=5d', stocks.chart_url('NVDA', '5d', '5m'))
        self.assertFalse(stocks.valid_ticker('Anthropic PBC'))
        self.assertTrue(stocks.valid_ticker('MC.PA') and stocks.valid_ticker('^GSPC'))

    def test_csv_and_chart(self):
        meta, rows = stocks.parse_chart(chart(FIRST_DAY), DAY)
        lines = stocks.to_csv(rows, meta).splitlines()
        self.assertEqual(lines[0], 'time_local,unix_time,open,high,low,close,volume')
        self.assertEqual(lines[2], '2026-11-19 11:48,%d,111.5,112.5,110.0,111.13,140269027' % (OPEN + 7860))
        self.assertEqual(stocks.draw_chart(rows, meta, 'ANT').size, (1000, 520))
