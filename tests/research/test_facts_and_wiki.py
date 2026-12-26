"""Figures in articles and Wikimedia lookups."""

import unittest

import pytest

pytest.importorskip('mcp')

from cuttings.research import facts, wiki  # noqa: E402
from tests.mcp_server import test_sources_and_manifest  # noqa: E402


class TestFacts(unittest.TestCase):

    def test_figures_in_their_forms(self):
        self.assertEqual(facts.figures('raised $81.3B'), [('USD', 81.3e9, '$81.3B')])
        self.assertEqual(facts.figures('93,500 million dollars'), [('USD', 93.5e9, '93,500 million dollars')])
        self.assertEqual(facts.figures('up 17% on the day'), [('%', 17.0, '17%')])
        self.assertEqual(facts.figures('in 2026, 5 m away, 2,000 staff'), [])  # years, distances, plain counts

    def test_same_figure_from_several_sources(self):
        observations = [('Fox Business', 'USD', 81.3e9, '$81.3B', 's1', 'u1'), ('CNBC', 'USD', 93.5e9, '$93.5 billion', 's2', 'u2'),
                        ('Reuters', 'USD', 93.47e9, '$93.47bn', 's3', 'u3'), ('CNBC', '%', 17.0, '17%', 's4', 'u2')]
        groups = facts.group(observations)
        self.assertEqual([(facts.money(g['kind'], g['value']), g['sources']) for g in groups],
                         [('$93.47 billion', ['CNBC', 'Reuters']), ('17%', ['CNBC']), ('$81.3 billion', ['Fox Business'])])

    def test_figures_about_another_company_are_told_apart(self):
        claim = 'Anthropic IPO raised'
        subject = facts.subject_words(claim)
        self.assertEqual(subject, ['anthropic'])
        cases = {'Anthropic (ANT) raised $81.3 billion in its IPO.': None,              # its own ticker
                 'Anthropic Raises $81.3 Billion In Record IPO': None,                  # a headline's capitals
                 'The Anthropic IPO beat SpaceX\u2019s $75 billion listing.': 'SpaceX',
                 'Anthropic\u2019s IPO topped Facebook\u2019s 2012 IPO of $16 billion.': 'Facebook',
                 'SpaceX listed in June; Anthropic\u2019s IPO later raised $81.3 billion.': None}  # far from the figure
        for sentence, expected in cases.items():
            written = facts.figures(sentence)[0][2]
            self.assertEqual(facts.about(sentence, written, subject, claim), expected, sentence)

    def test_only_sentences_about_the_claim(self):
        text = ('Anthropic raised $93.5 billion in its IPO. The weather was fine at 20 degrees.\n'
                'Nvidia shares rose 4% after the IPO day. Separately, OpenAI raised $40 billion in March.')
        found = facts.evidence(text, 'Anthropic IPO raised')
        self.assertEqual([s for s, _ in found], ['Anthropic raised $93.5 billion in its IPO.'])


class TestWiki(unittest.TestCase):

    def test_commons_files_with_exact_licence(self):
        item = wiki.files(test_sources_and_manifest.commons_reply(('File:Jensen Huang.jpg', 'image/jpeg', 'CC BY-SA 4.0',
                                         '<a href="//commons.wikimedia.org/wiki/User:A">Anders &amp; Eidesvik</a>')))[0]
        self.assertEqual((item['author'], item['license'], item['description']), ('Anders & Eidesvik', 'CC BY-SA 4.0',
                                                                                  'Jensen Huang at Stanford'))
        self.assertEqual(wiki.licence_text(item), 'CC BY-SA 4.0 - by Anders & Eidesvik (attribution required) '
                                                  '[restrictions: personality] https://creativecommons.org/licenses/by-sa/4.0')

    def test_logo_claims(self):
        entity = {'claims': {'P154': [{'rank': 'normal', 'mainsnak': {'datavalue': {'value': 'Old logo.svg'}}},
                                      {'rank': 'preferred', 'mainsnak': {'datavalue': {'value': 'Logo 2018.svg'}}},
                                      {'rank': 'deprecated', 'mainsnak': {'datavalue': {'value': 'Ancient.png'}}}]},
                  'labels': {'en': {'value': 'Uber'}}}
        self.assertEqual(wiki.logo_files(entity), ['Logo 2018.svg', 'Old logo.svg', 'Ancient.png'])
        self.assertEqual(wiki.label(entity), 'Uber')
        self.assertEqual(wiki.logo_files({}), [])
