"""Checks over a whole story map (no network): what a script built on it could get wrong. Views that later
events may have changed, people without a role recorded on an event's date, one event dated two ways, events
resting on one source, questions where one side alone is heard, quotes only an outlet reports, long silences in
the timeline. Each finding is (kind, ids, text); none of them blocks anything - they are questions to answer."""

import re

from cuttings.media import timed_words
from cuttings.research import story_map

GAP_SHARE = 0.25        # a silence longer than this share of the whole timeline is named
GAP_DAYS = 120          # ... and at least this long
GAP_TIMES = 2.5         # ... and this many times the usual spacing of the other events
SAME_EVENT = 0.6        # share of the shorter description's words two events share to look like one event


def _words(text):
    return set(w for w in timed_words.fold(text).split() if len(w) > 3)


def _people(story):
    return {p['id']: p for p in story.get('people') or []}


def stale_views(story):
    """A person's latest view on a question, older than an event they took part in afterwards."""
    found, events = [], sorted(story.get('events') or [], key=lambda e: story_map.first_day(e['date']))
    people = _people(story)
    for question, by_person in story_map.positions_by_question(story).items():
        for pid, items in by_person.items():
            latest = items[-1]
            said = story_map.first_day(latest['date'])
            later = [e for e in events if pid in (e.get('people') or []) and story_map.first_day(e['date']) > said]
            if later:
                found.append(('stale view', [latest['id'], later[-1]['id']],
                              "%s's latest recorded view on %r is from %s (%s), but they took part in %d later event(s), "
                              "the last %s (%s): is the view still theirs? Look for what they said then." % (
                                  people.get(pid, {}).get('name', pid), question, latest['date'], latest['id'], len(later),
                                  later[-1]['date'], later[-1]['what'])))
    return found


def roles_missing(story):
    """People in an event who have roles recorded, none of them on the event's date."""
    found, people = [], _people(story)
    for event in story.get('events') or []:
        for pid in event.get('people') or []:
            person = people.get(pid)
            if person and person.get('roles') and not story_map.roles_at(person, event['date']):
                found.append(('role at the time', [event['id'], pid],
                              '%s held none of their recorded roles on %s (%s): name them by what they were then, not '
                              'by a later or earlier title.' % (person['name'], event['date'], event['id'])))
    return found


def dated_twice(story):
    """Two events with much the same description and different dates: one event, sources disagreeing?"""
    found, events = [], story.get('events') or []
    for number, first in enumerate(events):
        for second in events[number + 1:]:
            a, b = _words(first['what']), _words(second['what'])
            if not a or not b or first['date'] == second['date']:
                continue
            if len(a & b) / float(min(len(a), len(b))) >= SAME_EVENT:
                found.append(('dated twice', [first['id'], second['id']],
                              '%s (%s) and %s (%s) look like one event dated two ways - which source is right? '
                              '(read_article lists the dates each text gives)' % (first['id'], first['date'],
                                                                                 second['id'], second['date'])))
    return found


def one_source(story):
    """Events resting on one outlet only."""
    found = []
    for event in story.get('events') or []:
        outlets = set((s.get('site') or s.get('url') or s.get('ref') or '').lower() for s in event.get('sources') or [])
        if len(outlets) < 2:
            found.append(('one source', [event['id']], '%s (%s) rests on one source (%s): a second outlet makes it an '
                          'event, not a claim.' % (event['id'], event['what'][:80], ', '.join(sorted(outlets)) or '?')))
    return found


def one_side(story):
    """Questions where all recorded views come from one person, or all say the same."""
    found, people = [], _people(story)
    for question, by_person in story_map.positions_by_question(story).items():
        latest = [items[-1] for items in by_person.values()]
        if len(by_person) == 1:
            pid = next(iter(by_person))
            found.append(('one side', [p['id'] for p in latest],
                          'On %r only %s is heard: who answers them? (the other side, an expert, the people it '
                          'concerns)' % (question, people.get(pid, {}).get('name', pid))))
        elif len(set(timed_words.fold(p['stance']) for p in latest)) == 1:
            found.append(('one side', [p['id'] for p in latest],
                          'On %r every recorded view is the same (%s): is there no other one?' % (question, latest[0]['stance'])))
    return found


def reported_only(story):
    """People whose every recorded view is an outlet's account, never their own words."""
    found, people = [], _people(story)
    by_person = {}
    for position in story.get('positions') or []:
        by_person.setdefault(position['person'], []).append(position)
    for pid, items in by_person.items():
        if all(re.match(r'reported', p['words']) for p in items):
            found.append(('no own words', [p['id'] for p in items],
                          "Every view of %s is in an outlet's words: find them saying it (an interview, a speech, "
                          'their own post) before putting words in their mouth.' % people.get(pid, {}).get('name', pid)))
    return found


def gaps(story):
    """Long silences between consecutive events."""
    events = sorted(story.get('events') or [], key=lambda e: story_map.first_day(e['date']))
    if len(events) < 3:
        return []
    span = (story_map.first_day(events[-1]['date']) - story_map.first_day(events[0]['date'])).days or 1
    spacing = [(story_map.first_day(b['date']) - story_map.first_day(a['date'])).days for a, b in zip(events, events[1:])]
    found = []
    for number, (before, after) in enumerate(zip(events, events[1:])):
        days = spacing[number]
        others = sorted(spacing[:number] + spacing[number + 1:])
        usual = others[len(others) // 2] if others else 0
        # long, a real share of the whole, and far longer than the map's usual spacing (evenly spread years are
        # not silences)
        if days >= GAP_DAYS and days >= span * GAP_SHARE and days >= GAP_TIMES * max(usual, 1):
            found.append(('gap', [before['id'], after['id']],
                          'Nothing recorded between %s (%s) and %s (%s), %d months: what happened then? '
                          '(timeline(topic, since=..., until=...) for that period)' % (
                              before['date'], before['id'], after['date'], after['id'], round(days / 30.4))))
    return found


def unread(story, read):
    """Event sources whose text was never read (read: the set of references whose text is kept)."""
    found = []
    for event in story.get('events') or []:
        missing = [s['ref'] for s in event.get('sources') or [] if s['ref'] not in read]
        if missing:
            found.append(('not read', [event['id']], '%s cites %s without its text read: read_article it, so its dates '
                          'and words are checked.' % (event['id'], ', '.join(missing))))
    return found


CHECKS = (stale_views, roles_missing, dated_twice, one_source, one_side, reported_only, gaps)


def check(story, read=None):
    """Every finding: [(kind, ids, text)]."""
    found = []
    for run in CHECKS:
        found += run(story)
    if read is not None:
        found += unread(story, read)
    return found
