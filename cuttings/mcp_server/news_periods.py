"""News of a period: search_news(since, until) and the timeline - Google News' own date range, results in time
order, and a word when one search mixes years (a 2016 article among 2026 ones is a different event)."""

import datetime

from mcp.server.mcpserver.exceptions import ToolError

from cuttings.research import text_dates
from cuttings.search.news import client as news_client

EARLIEST = datetime.date(1995, 1, 1)


def period(since, until, today=None):
    """(since day, until day, Google's date range) from 'YYYY', 'YYYY-MM' or 'YYYY-MM-DD' bounds; either may be
    left out (from the start of online news, until today)."""
    today = today or datetime.date.today()
    try:
        first = text_dates.bound(since) if since else EARLIEST
        last = min(text_dates.bound(until, end=True), today) if until else today
    except ValueError as e:
        raise ToolError('%s.' % e)
    if first > last:
        raise ToolError('since (%s) is after until (%s).' % (first, last))
    return first, last, news_client.date_range(first, last)


def oldest_first(records):
    """The records by publication date, oldest first; undated ones last, in their order."""
    return sorted(records, key=lambda r: (not r.get('published'), r.get('published') or ''))


def spread(records):
    """'Published: 2016 (2), 2026 (8)' when the results come from more than one year, else ''."""
    years = {}
    for record in records:
        year = (record.get('published') or '')[:4]
        if year:
            years[year] = years.get(year, 0) + 1
    if len(years) < 2:
        return ''
    return ('Published: %s - more than one year: older articles are about earlier events (since=/until= keep '
            'to one period; timeline() goes period by period)' % ', '.join('%s (%d)' % kv for kv in sorted(years.items())))
