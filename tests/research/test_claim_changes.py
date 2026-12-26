"""Changes of any kind, their period, and the sign from the words."""

import unittest
from unittest import mock

import pytest

pytest.importorskip('mcp')

from cuttings.mcp_server import claim_sources  # noqa: E402
from cuttings.mcp_server.tools import claims as tools_claims  # noqa: E402
from cuttings.research import claim_checks, claim_words  # noqa: E402
from tests.support import SessionTest  # noqa: E402


MARKET = [
    {'id': 'c1', 'entity': 'Global smartphone market', 'metric': 'shipments', 'definition': 'yoy_change_pct',
     'value': -19, 'unit': '%', 'as_of': '2026-Q3', 'source': 'Counterpoint', 'note': 'shipments fell 19% YoY'},
    {'id': 'c2', 'entity': 'Global smartphone market', 'metric': 'revenue', 'definition': 'yoy_change_pct', 'value': 3,
     'unit': '%', 'as_of': '2026-Q3', 'source': 'Counterpoint', 'note': 'revenue grew 3% YoY'},
    {'id': 'c3', 'entity': 'Global smartphone market', 'metric': 'revenue', 'definition': 'value', 'value': 114e9,
     'unit': 'USD', 'as_of': '2026-Q3', 'source': 'Counterpoint'},
    {'id': 'c6', 'entity': 'Apple', 'metric': 'share of global smartphone revenue', 'definition': 'value', 'value': 50,
     'unit': '%', 'as_of': '2026-Q3', 'source': 'Counterpoint'},
    {'id': 'c9', 'entity': 'Apple', 'metric': 'US smartphone shipment share', 'definition': 'value', 'value': 50,
     'unit': '%', 'as_of': '2025-Q3', 'source': 'Counterpoint'},
    {'id': 'c10', 'entity': 'Apple', 'metric': 'US smartphone shipment share', 'definition': 'value', 'value': 57,
     'unit': '%', 'as_of': '2026-Q3', 'source': 'Counterpoint'},
]


def verdicts(line, known=MARKET, about=('Global smartphone market',)):
    return claim_checks.check_text(line, known, list(about))


class TestAnyChangeDefinition(unittest.TestCase):

    def test_year_on_year_changes_are_changes(self):
        found = verdicts('Phone shipments fell 19% this quarter, year on year.')
        self.assertEqual([s for s, _ in found], ['ok'])
        self.assertIn('yoy_change_pct', found[0][1])
        found = verdicts('Yet revenue rose 3% to $114 billion.')
        self.assertEqual([s for s, _ in found], ['ok', 'ok'])
        # the club's points, a region's rainfall: any change definition, whatever it is called
        rain = [{'entity': 'Valencia', 'definition': 'rainfall_growth', 'value': 40, 'unit': '%', 'as_of': '2026-10',
                 'source': 'AEMET'}]
        self.assertEqual(verdicts('Rain rose 40% in Valencia.', rain, ['Valencia'])[0][0], 'ok')
        self.assertTrue(claim_checks.is_change(rain[0]))
        self.assertEqual(claim_checks.show(rain[0], written=False), '+40.00%')

    def test_the_period_the_line_says_must_be_the_claims(self):
        found = verdicts('Shipments fell 19% today.')
        self.assertEqual(found[0][0], 'other')
        self.assertIn('year on year', found[0][1])
        self.assertEqual(claim_words.periods('down 4% quarter-on-quarter'), {'quarter on quarter'})
        self.assertEqual(claim_words.claim_period({'definition': 'day_change_pct'}), 'the day')

    def test_two_figures_of_the_same_value_told_apart_by_their_words(self):
        """Apple's US share a year ago (50%) is not its share of global revenue (50%)."""
        found = verdicts('In the US, Apple went from 50% of shipments a year ago to 57%.', about=['Apple'])
        self.assertIn('US smartphone shipment share, as of 2025-Q3', found[0][1])
        found = verdicts('Apple now takes 50% of all smartphone revenue.', about=['Apple'])
        self.assertIn('share of global smartphone revenue', found[0][1])

    def test_a_percent_is_never_offered_a_money_figure(self):
        share = [{'entity': 'Apple', 'definition': 'value', 'value': 50, 'unit': '%', 'as_of': '2026-Q3', 'source': 'X',
                  'what': 'share 50%'},
                 {'entity': 'Apple', 'definition': 'value', 'value': 114e9, 'unit': 'USD', 'as_of': '2026-Q3',
                  'source': 'X'}]
        with mock.patch.object(claim_checks, 'claim_meanings', side_effect=lambda c: {'market_value'}):
            found = claim_checks.check_text('Apple rose 50%.', share, ['Apple'])
        self.assertEqual(found[0][0], 'wrong')
        self.assertNotIn('billion', found[0][1])


class TestClaimSign(SessionTest):

    def test_a_note_that_says_fell_gives_the_minus(self):
        reply = tools_claims.claims(action='add', entity='Global smartphone market', metric='shipments',
                                  definition='value', value='19%', note='shipments fell 19% year on year',
                                  as_of='2026-Q3', source='Counterpoint')
        self.assertIn('stored as -19.00%', reply)
        saved = claim_sources.claims()
        self.assertEqual(saved[0]['value'], -19)
        self.assertIn('shipments,', reply)   # the list shows the metric
        reply = tools_claims.claims(action='add', entity='Global smartphone market', metric='revenue',
                                  definition='yoy_change_pct', value='3%', note='revenue rose 3% as shipments fell 19%',
                                  as_of='2026-Q3', source='Counterpoint')
        self.assertEqual(claim_sources.claims()[-1]['value'], 3)   # the figure is placed in its words
        self.assertIn("definition 'yoy_change_pct' is the project's own", reply)
        self.assertIn('a change over year on year', reply)

    def test_both_directions_without_the_figure_warns(self):
        reply = tools_claims.claims(action='add', entity='Team', metric='goals up, conceded down', definition='value',
                                  value='12%', note='', as_of='2026', source='League')
        self.assertIn('both a rise and a fall', reply)
