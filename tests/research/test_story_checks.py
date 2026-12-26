"""Checks over a whole story map: stale views, roles at the time, one event dated twice, one source, one side,
no own words, silences, unread sources."""

import unittest

from cuttings.research import story_checks

AZIZ = {'id': 'p-1', 'name': 'Aziz', 'roles': [{'role': 'President', 'since': '2009-08-05', 'until': '2019-08-01'}]}
OPPOSITION = {'id': 'p-2', 'name': 'Tawassoul'}


def event(number, date, what, people=('p-1',), sites=('BBC', 'RFI')):
    return {'id': 'ev-%d' % number, 'date': date, 'what': what, 'people': list(people),
            'sources': [{'ref': 'news-%d%s' % (number, site), 'site': site} for site in sites]}


def position(number, person, date, stance, words='own words', question='A third term'):
    return {'id': 'pos-%d' % number, 'person': person, 'question': question, 'stance': stance, 'quote': 'q',
            'words': words, 'date': date, 'source': {'ref': 'news-x'}}


def kinds(story, read=None):
    return [kind for kind, _, _ in story_checks.check(story, read)]


class TestStoryChecks(unittest.TestCase):

    def test_a_clean_map_has_nothing_to_ask(self):
        story = {'people': [AZIZ, OPPOSITION],
                 'events': [event(1, '2016-10', 'Aziz rules out a third term'), event(2, '2017-08', 'Referendum held'),
                            event(3, '2018-09', 'Aziz says the constitution is not untouchable')],
                 'positions': [position(1, 'p-1', '2018-09-21', 'open to change'),
                               position(2, 'p-2', '2018-10-01', 'against')]}
        self.assertEqual(kinds(story), [])

    def test_a_view_older_than_a_later_event(self):
        story = {'people': [AZIZ, OPPOSITION], 'events': [event(1, '2018-09', 'Constitution not untouchable')],
                 'positions': [position(1, 'p-1', '2016-10-21', 'the limit stays'), position(2, 'p-2', '2016', 'against')]}
        found = story_checks.stale_views(story)
        self.assertEqual(found[0][1], ['pos-1', 'ev-1'])
        self.assertIn("Aziz's latest recorded view", found[0][2])

    def test_no_role_on_the_date(self):
        story = {'people': [AZIZ], 'events': [event(1, '2021-03', 'Aziz charged with corruption')], 'positions': []}
        self.assertEqual(kinds(story), ['role at the time'])

    def test_one_event_dated_two_ways(self):
        story = {'people': [AZIZ], 'positions': [],
                 'events': [event(1, '2017-08-05', 'Referendum abolishing the senate held', people=()),
                            event(2, '2017-08-06', 'Senate abolishing referendum held', people=())]}
        self.assertIn('dated twice', kinds(story))

    def test_one_source_one_side_reported_only(self):
        story = {'people': [AZIZ], 'events': [event(1, '2016-10', 'Statement', sites=('BBC',))],
                 'positions': [position(1, 'p-1', '2016-10-21', 'against', words='reported by BBC')]}
        self.assertEqual(sorted(kinds(story)), ['no own words', 'one side', 'one source'])

    def test_everyone_saying_the_same(self):
        story = {'people': [AZIZ, OPPOSITION], 'events': [],
                 'positions': [position(1, 'p-1', '2019-01', 'against'), position(2, 'p-2', '2019-02', 'Against')]}
        self.assertIn('every recorded view is the same', story_checks.one_side(story)[0][2])

    def test_a_long_silence(self):
        story = {'people': [], 'positions': [],
                 'events': [event(1, '2016-10', 'a', people=()), event(2, '2016-12', 'b', people=()),
                            event(3, '2019-01', 'c', people=())]}
        found = story_checks.gaps(story)
        self.assertEqual(found[0][1], ['ev-2', 'ev-3'])
        self.assertIn('25 months', found[0][2])

    def test_unread_sources(self):
        story = {'people': [], 'positions': [], 'events': [event(1, '2016-10', 'a', people=())]}
        self.assertEqual(kinds(story, read={'news-1BBC'}), ['not read'])
