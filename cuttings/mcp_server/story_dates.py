"""When a story was first reported: an outlet writing about it today does not make it today's news. The headlines
of one period start where the period starts; a wider News search for the story's words finds the earlier
reports (Meta's Muse Video 2 announced on 16 Dec came up as "today" because Al Jazeera wrote about it today)."""

import datetime

from mcp.server.mcpserver.exceptions import ToolError

from cuttings.mcp_server import formatting, result_store, same_day, searches
from cuttings.research import story_angles
from cuttings.search import google_params

DAYS = {'past-hour': 1 / 24.0, 'past-24-hours': 1, 'past-7-days': 7, 'past-month': 31, 'past-year': 366}
WIDER = {'past-hour': 'past-7-days', 'past-24-hours': 'past-month', 'past-7-days': 'past-month',
         'past-month': 'past-year'}
FOUND = 20          # results of a wider search


def period_start(time, now=None):
    """The first day of the period searched, 'YYYY-MM-DD' (today for past-24-hours and past-hour)."""
    now = now or datetime.datetime.now()
    hours = google_params.HOURS.match(time or '')
    days = int(hours.group(1)) / 24.0 if hours else DAYS.get(time, 7)
    return (now - datetime.timedelta(days=days)).date().isoformat()


def wider_search(group, time, language=None, country=None):
    """The earliest result of a wider News search for the story's words that is about the story (it has most of
    those words: three in five, two at least), or None. Raises ToolError when Google does not answer now."""
    wider = WIDER.get(time) or ('past-7-days' if google_params.HOURS.match(time or '') else None)
    if not wider:
        return None
    query = story_angles.story_query(group)
    asked = [query, wider, language, country]
    records, _ = same_day.search('first-reported', asked, lambda: searches.news_records(
        query, FOUND, time=wider, language=language, country=country))
    wanted = story_angles.key_words(query)        # the story's own words: most of them, not any two of a cluster
    need = max(2, -(-len(wanted) * 3 // 5))
    about = [r for r in records or [] if r.get('published')
             and len(story_angles.key_words(r.get('title')) & wanted) >= min(need, len(wanted))]
    return min(about, key=lambda r: r['published']) if about else None


def mark(groups, time, most, language=None, country=None):
    """Sets 'first_record' and 'late' on the first `most` groups; returns a line when Google stopped the checks,
    else ''. A story first reported before the period is late coverage, not new."""
    start, stopped = period_start(time), ''
    for number, group in enumerate(groups):
        first = min((r for r in group['records'] if r.get('published')), key=lambda r: r['published'], default=None)
        if number < most and not stopped:
            try:
                earlier = wider_search(group, time, language, country)
            except ToolError as e:
                stopped = ('First reports checked for %d of the stories: Google did not answer the next search (%s).'
                           % (number, formatting.short(str(e), 140)))
                earlier = None
            if earlier is not None and (first is None or earlier['published'] < first['published']):
                first = earlier
            group['checked'] = number < most and not stopped
        group['first_record'] = first
        group['late'] = bool(first and first['published'][:10] < start)
    return stopped


def keep_groups(groups, topic=None):
    """Each headline knows the other headlines of its story (read_article reads another outlet when one refuses),
    and the topic searched (its words say nothing of which story a headline is)."""
    records = []
    for group in groups:
        ids = [r['id'] for r in group['records'] if r.get('id')]
        for record in group['records']:
            record['story_group'] = ids
            record['story_topic'] = topic
            records.append(record)
    result_store.keep(records)


def when_line(group):
    """', first reported 2026-12-16 (Meta, news-a3), newest 2026-12-21 - before this period: late coverage, not new'."""
    first, newest = group.get('first_record'), group.get('newest') or ''
    if not first:
        return ', %s' % newest[:16] if newest else ''
    text = ', first reported %s (%s, %s)' % (first['published'][:16], first.get('source') or first.get('site') or '?',
                                             first.get('id') or '?')
    if newest and newest[:10] != first['published'][:10]:
        text += ', newest %s' % newest[:16]
    if group.get('late'):
        text += ' - first reported before this period: late coverage, not new'
    elif not group.get('checked'):
        text += ' (earliest of these headlines; no wider search)'
    return text
