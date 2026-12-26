"""Numbers that are not prices and written forms of claims."""

import unittest

import pytest

from mcp.server.mcpserver.exceptions import ToolError

pytest.importorskip('mcp')

from cuttings.mcp_server.tools import claims as tools_claims  # noqa: E402
from cuttings.research import claim_checks, claim_numbers, line_evidence  # noqa: E402
from tests.support import SessionTest  # noqa: E402


class TestNumbersThatAreNotPrices(unittest.TestCase):

    def test_a_fund_of_up_to_50_billion_is_not_a_close(self):
        fund = {'entity': 'European Union', 'definition': 'value', 'value': 5e10, 'unit': 'EUR', 'as_of': '2026',
                'source': 'Reuters', 'what': 'fund of up to €50 billion'}
        close = {'entity': 'Intel (INTC)', 'definition': 'close', 'value': 50.0, 'unit': 'USD', 'as_of': '2026-10-30',
                 'source': 'Yahoo'}
        results = claim_checks.check_text('A fund of up to €50 billion would back defence projects.', [fund, close])
        self.assertEqual([s for s, _ in results], ['ok'])
        number = claim_numbers.numbers('up to €50 billion')[0]
        self.assertIsNone(claim_numbers.wording('up to €50 billion', number))

    def test_prices_still_checked(self):
        close = {'entity': 'Intel', 'definition': 'close', 'value': 65.76, 'unit': 'USD', 'as_of': '2026-10-30', 'source': 'Y'}
        low = {'entity': 'Intel', 'definition': 'intraday_low', 'value': 64.67, 'unit': 'USD', 'as_of': '2026-10-30', 'source': 'Y'}
        self.assertEqual(claim_checks.check_text('Intel closed at $64.67.', [close, low])[0][0], 'wrong')
        self.assertEqual(claim_checks.check_text('Shares rose to $65.76.', [close, low])[0][0], 'ok')

    def test_a_target_year_is_not_when_the_line_happens(self):
        self.assertEqual(line_evidence.line_years('Emissions must halve by 2030.'), set())
        self.assertEqual(line_evidence.line_years("L'objectif d'ici 2030 reste loin."), set())
        self.assertEqual(line_evidence.line_years('The worst flood since 1957 hit Valencia in 2024.'), {'2024'})
        assets = [('img-1', {'verdicts': {'X': {'shows': True, 'specificity': 'specific'}}, 'date': '2020-05-01'})]
        self.assertEqual([p for p in line_evidence.check_line('The bloc aims for net zero by 2030.', assets, []) if p[0] == 'date'], [])
        self.assertTrue([p for p in line_evidence.check_line('In 2024, the bloc voted.', assets, []) if p[0] == 'date'])


class TestClaimsWrittenForms(SessionTest):

    def test_figures_as_written(self):
        self.assertEqual(claim_numbers.parse_value('€50 billion')[:2], (5e10, 'EUR'))
        self.assertEqual(claim_numbers.parse_value('2030')[:2], (2030.0, ''))
        self.assertEqual(claim_numbers.parse_value('about a third')[:2], (round(100 / 3.0, 4), '%'))
        self.assertEqual(claim_numbers.parse_value('deux tiers')[0], round(200 / 3.0, 4))
        self.assertIsNone(claim_numbers.parse_value('a lot'))

    def test_add_keeps_the_written_form_and_shares_have_no_sign(self):
        tools_claims.claims(action='add', entity='Real Madrid', definition='value', value='about a third',
                          as_of='2026', source='UEFA', note='share of the budget spent on wages')
        tools_claims.claims(action='add', entity='Real Madrid', definition='value', value='33%', as_of='2026',
                          source='UEFA', metric='squad share')
        tools_claims.claims(action='add', entity='Valencia', definition='value', value='-12%', as_of='2026',
                          source='AEMET', note='rainfall down on the year')
        text = tools_claims.claims(action='list')
        self.assertIn('about a third (33.33%)', text)
        self.assertIn('= 33%', text)
        self.assertNotIn('+33', text)
        self.assertIn('-12% (-12.00%)', text)
        with self.assertRaises(ToolError):
            tools_claims.claims(action='add', entity='X', definition='value', value='many', as_of='2026', source='Y')

    def test_a_share_in_words_is_found_in_a_line(self):
        third = {'entity': 'Real Madrid', 'definition': 'value', 'value': 33.33, 'unit': '%', 'as_of': '2026',
                 'source': 'UEFA', 'written': 'about a third', 'what': 'wages share'}
        results = claim_checks.check_text('Wages eat a third of the budget.', [third])
        self.assertEqual(results[0][0], 'ok')

    def test_changes_keep_their_sign(self):
        self.assertEqual(claim_checks.show({'definition': 'day_change_pct', 'value': 21, 'unit': '%'}), '+21.00%')
        self.assertEqual(claim_checks.show({'definition': 'value', 'value': 33, 'unit': '%'}), '33%')
        self.assertEqual(claim_checks.show({'definition': 'value', 'value': 21, 'unit': '%', 'change': True}), '+21.00%')
