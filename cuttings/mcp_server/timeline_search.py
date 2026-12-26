"""The timeline's searches: Google News period by period for each wording of the topic (the article numbers, the
legal terms, the names: one phrase misses the analyses that use other words), and each of the project's own
outlets once over the whole range through the web search with site: (the local columns the News tab does not
list), its results put in the periods by their date; then each outlet's own feed and archive, read on its site
without Google (outlet_sources). Results are deduplicated across all searches. A long job keeps 15 s between
two Google searches, and a search already made today in the project is not sent again (same_day)."""

import re
import time

from mcp.server.mcpserver.exceptions import ToolError

from cuttings.mcp_server import news_periods, outlet_sources, same_day, searches, site_search, state
from cuttings.media import timed_words
from cuttings.research import story_angles, text_dates
from cuttings.search.news import client as news_client

NEWS_SEARCHES = 16      # News tab searches at most (periods x wordings)
SITE_SEARCHES = 12      # site searches at most (outlets x wordings)
MOST_PERIODS = 8


def plan(topic, also, sites, first, last):
    """(wordings, periods, [(site, wording)]): the searches to make, within the caps."""
    wordings = list(dict.fromkeys(w.strip() for w in [topic] + list(also or []) if w and w.strip()))
    most = max(2, min(MOST_PERIODS, NEWS_SEARCHES // len(wordings)))
    periods = text_dates.periods(first, last, most)
    # each wording on every outlet before the next wording: a cap never leaves an outlet out
    site_runs = [(site, wording) for wording in wordings for site in sites or []][:SITE_SEARCHES]
    return wordings, periods, site_runs


SITE_TAIL = re.compile(r'\s+[|\-–—]\s+[^|\-–—]{2,45}$')


def title_key(title):
    """A headline for comparison: without the site's name added at its end (" | أقلام", " - وكالة الأخبار
    المستقلة") nor the cut Google makes ("..."), folded, its first 40 letters: one column listed twice (cut by one
    search, whole in another) is one."""
    title = re.sub(r'\s*(\.\.\.|…)\s*$', '', title or '')
    title = SITE_TAIL.sub('', title)
    return timed_words.fold(title).replace(' ', '')[:40]


OUTLET_WORKERS = 4      # outlets read at once (each a second between its own requests)
CALM_GAP = 15           # seconds between two Google searches of a long job (Google's own lane keeps 5)


def _calm(last, gap, cancelled):
    """Wait until gap seconds after the last search sent (0: none yet), stopping early when cancelled."""
    while last and time.time() < last + gap and not cancelled():
        time.sleep(min(0.5, last + gap - time.time()))


def _place(record, periods):
    published = record.get('published') or ''
    day = text_dates.parse_day(published)
    if not day and re.fullmatch(r'\d{4}(-\d{2})?', published):
        day = text_dates.bound(published)          # a month or a year only: its first day
    return next(((a, b) for a, b in periods if day and a <= day <= b), None)


def run(topic, wordings, periods, site_runs, per_period, language, country, cancelled=lambda: False,
        said=lambda text: None, calm=0, fresh=False):
    """{'periods': [(first, last, [records] or None when not searched)], 'undated': [records], 'stopped': why or
    None, 'searches': how many were sent, 'reused': how many came from earlier today, 'outlets': [a line per
    outlet read on its own site]}. calm: seconds between two searches sent (a long job); fresh: send every
    search even when made today already."""
    found = {(a, b): [] for a, b in periods}
    total = len(periods) * len(wordings) + len(site_runs)
    searched, undated, stopped, made, reused, last = set(), [], None, 0, 0, 0.0

    seen = {}

    def keep(record, period):
        key = title_key(record.get('title'))
        if key in seen:                      # the same column on another site, or listed twice: one, "also on"
            first, other = seen[key], record.get('site') or record.get('source')
            if other and other != (first.get('site') or first.get('source')) and other not in first.setdefault('also_on', []):
                first['also_on'].append(other)
            return
        seen[key] = record
        (found[period] if period else undated).append(record)

    def ask(kind, asked, send):
        nonlocal made, reused, last
        def sent():
            nonlocal last
            _calm(last, calm, cancelled)
            if cancelled():
                return []
            last = time.time()
            return send()
        records, at = same_day.search(kind, asked, sent, fresh)
        if at:
            reused += 1
        else:
            made += 1
        return records

    for first, last_day in periods:
        for wording in wordings:
            if stopped or cancelled():
                break
            said('search %d of %d: %r, %s to %s' % (made + reused + 1, total, wording, first, last_day))
            try:
                records = ask('news', [wording, str(first), str(last_day), per_period, language, country],
                              lambda: searches.news_records(wording, per_period, time=news_client.date_range(first, last_day),
                                                            language=language, country=country))
            except ToolError as e:       # a CAPTCHA or Google's pause: what was found so far still counts
                stopped = str(e)
                break
            searched.add((first, last_day))
            for record in news_periods.oldest_first(records):
                keep(record, (first, last_day))
    since, until = periods[0][0], periods[-1][1]
    for site, wording in site_runs:
        if stopped or cancelled():
            break
        said('search %d of %d: site:%s %r' % (made + reused + 1, total, site, wording))
        try:
            records = ask('site', [site, wording, str(since), str(until), language, country],
                          lambda: site_search.records(wording, site, since, until, language, country))
        except ToolError as e:
            stopped = str(e)
            break
        for record in records:
            keep(record, _place(record, periods))
    # the outlets' own feeds and archives: no Google, so read even when Google stopped the searches
    outlets = []
    topics = [story_angles.key_words(w) for w in wordings]
    sites = list(dict.fromkeys(site for site, _ in site_runs))
    if sites and not cancelled():
        said("reading the outlets' own feeds and archives: %s" % ', '.join(sites))
        with state.ProjectPool(max_workers=OUTLET_WORKERS, thread_name_prefix='cuttings-outlet') as pool:
            answers = list(pool.map(lambda site: outlet_sources.read(
                site, since, until, topics, cancelled), sites))
        for records, line in answers:          # in the outlets' order, so the "also on" marks do not depend on timing
            outlets.append(line)
            for record in records:
                keep(record, _place(record, periods))
    return {'periods': [(a, b, news_periods.oldest_first(found[(a, b)]) if (a, b) in searched or found[(a, b)] else None)
                        for a, b in periods],
            'undated': undated, 'stopped': stopped, 'searches': made, 'reused': reused, 'outlets': outlets}
