"""Numbers, price histories and spans of time."""

import datetime
import unittest

import pytest

pytest.importorskip('mcp')

from cuttings.research import claim_checks, claim_history, claim_numbers, claim_spans, stocks  # noqa: E402


# ------------------------------------------------------------------ typed claims
CLAIMS = [dict(entity='Intel Corporation (INTC)', definition='close', value=65.76, unit='USD', as_of='2026-10-30',
               source='Yahoo Finance (daily bars)'),
          dict(entity='Intel Corporation (INTC)', definition='intraday_low', value=64.6712, unit='USD',
               as_of='2026-10-30 10:41 America/New_York', source='Yahoo Finance (1-minute bars)'),
          dict(entity='Intel Corporation (INTC)', definition='day_change_pct', value=-28.58, unit='%',
               as_of='2026-10-30', source='Yahoo Finance (daily bars)'),
          dict(entity='S&P 500 (^GSPC)', definition='day_change_pct', value=-1.82, unit='%', as_of='2026-10-30',
               source='Yahoo Finance (daily bars)')]


class TestNumbers(unittest.TestCase):

    def test_numbers_and_units(self):
        found = claim_numbers.numbers('Revenue: $16.5 billion, up 21%, 4 chips in 2026 at 64.67 دولار and ٦٥٫٧٦ $')
        self.assertEqual([(round(n['value'], 2), n['unit']) for n in found],
                         [(16.5e9, 'USD'), (21.0, '%'), (64.67, 'USD'), (65.76, '')])

    def test_the_low_used_as_a_close_is_wrong_with_the_right_figure(self):
        (severity, message), = claim_checks.check_text('Intel closed at $64.67.', CLAIMS)
        self.assertEqual(severity, 'wrong')
        self.assertIn('intraday_low', message)
        self.assertIn('$65.76', message)

    def test_right_meanings_are_ok_in_english_and_arabic(self):
        results = claim_checks.check_text('Intel fell to a low of $64.67 and closed at $65.76, down 28.6%.', CLAIMS)
        self.assertEqual([r[0] for r in results], ['ok', 'ok', 'ok'])
        (severity, message), = claim_checks.check_text('أغلق سهم إنتل عند ٦٥٫٧٦ دولار', CLAIMS)
        self.assertEqual(severity, 'ok')

    def test_unknown_numbers_point_to_the_claim_with_that_meaning(self):
        results = claim_checks.check_text('Intel closed at $64.10, down 26%.', CLAIMS)
        self.assertEqual([r[0] for r in results], ['other', 'other'])
        self.assertIn('$65.76', results[0][1])
        self.assertIn('-28.58%', results[1][1])
        self.assertNotIn('S&P', results[1][1])  # the line's own company first
        self.assertEqual(claim_checks.check_text('Revenue: $16.5 billion, up 21%.', CLAIMS)[1][0], 'unsourced')


def series(changes, start=datetime.date(2000, 1, 3), first=100.0):
    """Daily (date, close, adjusted close) from percent changes."""
    days, price, day = [(start, first, first)], first, start
    for change in changes:
        day += datetime.timedelta(days=1)
        price *= 1 + change / 100.0
        days.append((day, price, price))
    return days


class TestHistory(unittest.TestCase):

    def test_largest_fall_since_and_rank(self):
        days = series([1, -10, 2, 3, -5, 1, -8])
        facts = claim_history.history(days, days[-1][0])
        self.assertEqual(facts['fall_since'], (days[2][0], -10.0))   # -10% was larger than today's -8%
        self.assertEqual(facts['rank'], 2)

    def test_largest_in_the_data_says_where_the_data_starts(self):
        days = series([1, -3, 2, -30])
        facts = claim_history.history(days, days[-1][0])
        self.assertIsNone(facts['fall_since'])
        made = claim_history.history_claims('X', facts, 'Yahoo Finance', 'u')
        since = next(c for c in made if c['definition'] == 'largest_fall_since')
        self.assertEqual(since['value'], days[0][0].isoformat())
        self.assertIn('says nothing about earlier years', since['note'])
        self.assertFalse(any(c['definition'] == 'highest_close_since' for c in made))  # a fall: only the low

    def test_a_split_is_not_a_crash(self):
        days = series([1, 2, 1])
        day = days[-1][0] + datetime.timedelta(days=1)
        days.append((day, days[-1][1] / 2, days[-1][2] * 1.01))   # 2-for-1 split, really +1%
        facts = claim_history.history(days, day)
        self.assertGreater(facts['change_pct'], 0)


class TestYahooHistory(unittest.TestCase):

    def test_daily_bars_only(self):
        data = {'chart': {'result': [{'meta': {'dataGranularity': '3mo', 'gmtoffset': 0}, 'timestamp': [0],
                                      'indicators': {'quote': [{'close': [1]}]}}]}}
        with self.assertRaises(stocks.NoData):
            stocks.daily_history(data)
        self.assertIn('period1=0', stocks.history_url('INTC', now=1))
        self.assertNotIn('range=max', stocks.history_url('INTC', now=1))


# ------------------------------------------------------------------ spans of time
HISTORY = dict(entity='Intel Corporation (INTC)', definition='largest_fall_since', value='1980-03-17', unit='date',
               as_of='2026-10-30', source='Yahoo Finance, computed from daily closes', data_start='1980-03-17',
               note='the largest one-day fall in the data, which starts on 1980-03-17')


class TestSpans(unittest.TestCase):

    def test_spans_in_three_languages(self):
        self.assertEqual([s[:2] for s in claim_spans.spans('the worst day in 50 years, since 1974')], [(1974, None), (None, 50)])
        self.assertEqual(claim_spans.spans('worst in five decades')[0][:2], (None, 50))
        self.assertEqual(claim_spans.spans('pire séance depuis 1974')[0][:2], (1974, None))
        self.assertEqual(claim_spans.spans('أسوأ يوم منذ ٥٠ عاما')[0][:2], (None, 50))

    def test_further_back_than_the_data_is_wrong(self):
        (severity, message), = claim_spans.check_spans('Its worst day since 1974.', [HISTORY])
        self.assertEqual(severity, 'wrong')
        self.assertIn('starts on 1980-03-17', message)
        self.assertEqual(claim_spans.check_spans('Its worst day since 1987.', [HISTORY])[0][0], 'ok')

    def test_a_source_that_goes_back_that_far_supports_it(self):
        note = dict(entity='Intel', definition='value', value=-29.9, unit='%', as_of='Q3 2026', source='IBTimes AU',
                    note='Only 5 Jul 1974 (-29.9%) was worse (IBTimes AU)')
        (severity, message), = claim_spans.check_spans('Intel just had its worst day in 50 years.', [HISTORY, note])
        self.assertEqual(severity, 'ok')
        self.assertIn('IBTimes AU', message)

    def test_a_later_larger_move_is_wrong_for_any_subject(self):
        """Not only stocks: a rainfall record, say."""
        rain = dict(entity='Paris rainfall', definition='largest_rise_since', value='1998-06-01', unit='date',
                    as_of='2026-06-01', source='Météo-France', data_start='1900-01-01', note='wettest June since 1998')
        (severity, _), = claim_spans.check_spans('The wettest June since 1950.', [rain])
        self.assertEqual(severity, 'wrong')
