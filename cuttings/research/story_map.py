"""The story map of a project (no network): events in time, the people in them with their roles at the time, and
positions - who holds what view on which question, in their exact words, when, from which source. Claude reads
and records; these helpers keep the record honest: a quote must be in its source, an event cannot happen after
the article that reports it, a name close to a known one is asked about, a role belongs to its dates."""

import datetime
import difflib
import re

from cuttings.media import timed_words
from cuttings.research import text_dates

KINDS = ('decision', 'vote', 'statement', 'law', 'court', 'election', 'protest', 'appointment', 'meeting', 'launch',
         'deal', 'arrest', 'attack', 'report', 'other')
SAME_NAME = 0.85
QUOTED = r'[“«„"]\s*([^”»“"]{2,800}?)\s*[”»“"]'        # folded names this alike are asked about before a second person is added


# ------------------------------------------------------------------ dates
def when(value):
    """(the date as given - YYYY, YYYY-MM or YYYY-MM-DD -, its precision, its first day, its last day).
    'about 2016' and '~2016' mark an uncertain year. Raises ValueError for anything else."""
    text = str(value or '').strip()
    about = bool(re.match(r'^(about|circa|ca\.?|~|vers|حوالي|نحو)\s*', text, re.I))
    text = re.sub(r'^(about|circa|ca\.?|~|vers|حوالي|نحو)\s*', '', text, flags=re.I)
    first, last = text_dates.bound(text), text_dates.bound(text, end=True)
    precision = {4: 'year', 7: 'month'}.get(len(text), 'day')
    return ('about ' if about else '') + text, ('about ' if about else '') + precision, first, last


def first_day(value):
    return when(value)[2]


# ------------------------------------------------------------------ people
def fold_name(name):
    """A name folded for comparison: case, accents, hyphens, the Arabic article and 'ould'/'ولد' spacing."""
    folded = timed_words.fold(name)
    folded = re.sub(r'\b(al|el)\s+', 'al', folded)
    return re.sub(r'\s+', ' ', folded).strip()


def names_of(person):
    return [person['name']] + list(person.get('also') or [])


def close_names(name, people):
    """[(person, how alike)] of the people whose name or a spelling of it is close to name, the closest first:
    one person written two ways (Ould Bouboutt, Ould Boubout) must not become two."""
    wanted, found = fold_name(name), []
    for person in people:
        best = max(difflib.SequenceMatcher(None, wanted, fold_name(n)).ratio() for n in names_of(person))
        if best >= SAME_NAME:
            found.append((person, round(best, 2)))
    return sorted(found, key=lambda pair: -pair[1])


def person_named(name, people):
    """The person with exactly this name or spelling (folded), or None."""
    wanted = fold_name(name)
    return next((p for p in people if any(fold_name(n) == wanted for n in names_of(p))), None)


def roles_at(person, value):
    """The person's roles on that date (or within that month or year): [role text]."""
    try:
        _, _, first, last = when(value)
    except ValueError:
        return []
    held = []
    for role in person.get('roles') or []:
        start = text_dates.bound(role['since']) if role.get('since') else datetime.date.min
        end = text_dates.bound(role['until'], end=True) if role.get('until') else datetime.date.max
        if start <= last and end >= first:
            held.append(role['role'])
    return held


# ------------------------------------------------------------------ quotes
def quote_in(quote, text):
    """Where the quote stands in the text (folded: case, accents, punctuation and spacing do not matter) and
    whether those are the speaker's own words (inside quotation marks there): ('own words' | 'reported', the
    sentence it stands in) or None when the text does not hold it."""
    wanted = timed_words.fold(quote)
    if len(wanted.split()) < 3 or wanted not in timed_words.fold(text):
        return None
    for match in re.finditer(QUOTED, text):        # any length: « n'est pas intouchable » is three words
        if wanted in timed_words.fold(match.group(1)):
            return 'own words', match.group(1).strip()
    for sentence in re.split(r'(?<=[.!?؟])\s+', text):
        if wanted in timed_words.fold(sentence):
            return 'reported', sentence.strip()
    return 'reported', quote


# ------------------------------------------------------------------ the map's view
def _source_text(source):
    bits = [source.get('site') or source.get('ref'), (source.get('published') or '')[:10]]
    return ', '.join(b for b in bits if b)


def timeline_lines(story):
    """The events oldest first: date, what, who (with their role on that date), sources."""
    people = {p['id']: p for p in story.get('people') or []}
    events = sorted(story.get('events') or [], key=lambda e: (first_day(e['date']), e['id']))
    lines = []
    for event in events:
        who = []
        for pid in event.get('people') or []:
            person = people.get(pid)
            if person:
                roles = roles_at(person, event['date'])
                who.append('%s%s' % (person['name'], ' (%s)' % ', '.join(roles) if roles else ''))
        lines.append('%s  %s%s - %s%s\n      sources: %s' % (
            event['id'], event['date'], ' [%s]' % event['kind'] if event.get('kind') else '', event['what'],
            ' | who: %s' % '; '.join(who) if who else '', ' · '.join(_source_text(s) for s in event.get('sources') or [])))
    return lines


def positions_by_question(story):
    """{question: {person id: [positions oldest first]}}."""
    grouped = {}
    for position in story.get('positions') or []:
        grouped.setdefault(position['question'], {}).setdefault(position['person'], []).append(position)
    for people in grouped.values():
        for items in people.values():
            items.sort(key=lambda p: (first_day(p['date']), p['id']))
    return grouped


def position_lines(story):
    """Per question, per person, their positions in time: the latest marked, a changed stance said."""
    people = {p['id']: p for p in story.get('people') or []}
    lines = []
    for question, by_person in sorted(positions_by_question(story).items()):
        lines.append('Q: %s' % question)
        for pid, items in by_person.items():
            name = people.get(pid, {}).get('name', pid)
            for number, item in enumerate(items):
                # a changed view is a reading of the words, not a difference of wording: said when recorded
                changed = bool(item.get('changed'))
                lines.append('  %s  %s, %s: %s%s%s\n      «%s» (%s, %s)' % (
                    item['id'], name, item['date'], item['stance'], '  [changed]' if changed else '',
                    '  [latest]' if number == len(items) - 1 and len(items) > 1 else '',
                    item['quote'][:240], item['words'], _source_text(item['source'])))
    return lines


def people_lines(story):
    lines = []
    for person in story.get('people') or []:
        roles = ['%s (%s to %s%s)' % (r['role'], r.get('since') or '?', r.get('until') or 'now',
                                     ', %s' % r['source'] if r.get('source') else '') for r in person.get('roles') or []]
        also = ' / '.join(person.get('also') or [])
        lines.append('%s  %s%s%s%s' % (person['id'], person['name'], ' (also: %s)' % also if also else '',
                                       ' - ' + '; '.join(roles) if roles else ' - roles not recorded',
                                       ' | photo: %s' % person['photo'] if person.get('photo') else ''))
    return lines
