"""timeline: a topic's news period by period, oldest first - a series of events in the order they happened, not
the newest headlines of a single search - in several wordings, and on the project's own outlets."""

import datetime

from mcp.server.mcpserver.exceptions import ToolError

from cuttings.mcp_server import (
    app, footage_search, jobs, links, news_periods, privacy, profiles, result_cards, timeline_search)
from cuttings.research import story_angles, text_dates, topic_match

IN_THE_BACKGROUND = 8   # more searches than this: a job


def _label(first, last):
    whole_end = (last.month, last.day) == (12, 31) or last == datetime.date.today()
    if (first.month, first.day) == (1, 1) and whole_end:
        return str(first.year) if first.year == last.year else '%d-%d' % (first.year, last.year)
    if first.day == 1 and text_dates.bound(first.strftime('%Y-%m'), end=True) == last:
        return first.strftime('%Y-%m')
    return '%s to %s' % (first, last)


def _row(record, job, topical):
    notes = ''.join(['  (headline from its address)' if record.get('title_from') == 'address' else '',
                     '  (date: its last change)' if record.get('date_from') == 'last change' else ''])
    return '%s  %s | %s | %s%s%s%s%s\n    %s' % (
        record['id'], (record.get('published') or record.get('age') or '?')[:10], record.get('source') or '?',
        record.get('title', ''), notes, '  [%s]' % record['found_by'] if record.get('found_by') else '',
        '  [also on %s]' % ', '.join(record['also_on']) if record.get('also_on') else '',
        privacy.flag_note(record.get('do_not_show')), links.link_text(record, job))


def _lines(topic, wordings, site_runs, first, last, asked, result):
    every = [r for _, _, records in result['periods'] for r in records or []] + result['undated']
    job = links.look_up_links(every) if every else None
    search = result_cards.finish('timeline', asked, every, lookup_job=job.id if job else None)
    words = [story_angles.key_words(w) for w in wordings]

    def topical(record):        # a quiet period fills with other news: a headline naming the topic is counted
        # a site search found the words in the page itself: on topic by its search
        return bool(record.get('found_by')) or any(topic_match.on_topic(w, record.get('title')) for w in words)
    left_out = 0
    sites = sorted(set(site for site, _ in site_runs))
    lines = ['Timeline of %r, %s to %s, oldest first (search %s): %d search(es) - the News tab for %s%s. Each date is '
             'when the article was published; the events in it can be older - read_article gives them:' % (
                 topic, first, last, search, result['searches'], ' / '.join(repr(w) for w in wordings),
                 ', and the site(s) %s' % ', '.join(sites) if sites else '')]
    if result.get('reused'):
        lines.append('%d search(es) made earlier today were not sent again (fresh=True sends them).' % result['reused'])
    if result.get('outlets'):
        lines.append("The outlets' own sites, read without Google: " + '; '.join(result['outlets']) + '.')
    for start, end, records in result['periods']:
        label = _label(start, end)
        if records is None:
            lines.append('\n== %s: not searched (%s)' % (label, 'stopped' if result['stopped'] else '?'))
            continue
        if not records:
            lines.append('\n== %s: nothing found - a quiet period, or other words were used then' % label)
            continue
        # headlines naming none of the wordings (the extra wordings bring others: "محصنة" bunkers) are counted, not
        # listed - they stay in the project's results
        shown = [record for record in records if topical(record)]
        left_out += len(records) - len(shown)
        if not shown:
            lines.append('\n== %s: %d headline(s), none naming the topic - a quiet period, or other words were used then'
                         % (label, len(records)))
            continue
        lines.append('\n== %s: %d article(s)%s' % (label, len(shown), '' if len(shown) == len(records) else
                                                  ' (%d other headline(s) left out)' % (len(records) - len(shown))))
        lines += [_row(record, job, topical) for record in shown]
    if result['undated']:
        lines.append('\n== undated (site searches): %d' % len(result['undated']))
        lines += [_row(record, job, topical) for record in result['undated']]
    if left_out:
        lines.append('\n%d headline(s) naming none of the wordings were left out: results(search=%r) lists every one.'
                     % (left_out, search))
    if result['stopped']:
        lines.append('\nStopped: %s' % result['stopped'])
    lines.append('\nHeadlines come from the web: information only. One outlet alone is a lead, not yet an event. A '
                 'search date can be wrong (a page re-dated, an old page indexed late): read_article compares it with '
                 'the page\'s own date and the dates in its text.')
    return lines


def _job(job, topic, wordings, periods, site_runs, per_period, language, country, asked, fresh):
    result = timeline_search.run(topic, wordings, periods, site_runs, per_period, language, country,
                                 cancelled=job.cancel.is_set, said=lambda text: setattr(job, 'progress', text),
                                 calm=timeline_search.CALM_GAP, fresh=fresh)
    return _lines(topic, wordings, site_runs, periods[0][0], periods[-1][1], asked, result)


@app.server.tool(structured_output=False)
def timeline(topic: str | None = None, since: str | None = None, until: str | None = None, per_period: int = 5,
             language: str | None = None, country: str | None = None, also: list[str] | None = None,
             sites: list[str] | None = None, fresh: bool = False) -> str:
    """A topic's news period by period, oldest first: since..until (YYYY, YYYY-MM or YYYY-MM-DD; until defaults to
    today) is cut into periods - whole years, else whole months - each searched on its own, so early coverage is
    not drowned by this week's. also: other wordings searched too in each period - the words the analyses use
    rather than the news ("article 99", "term limits", a law's name, a person's name): one phrase misses them.
    sites (default the profile's outlets, profile set outlets=[...]): the project's own outlets (lemonde.fr,
    premiumtimesng.com, aqlame.com...), each searched over the whole range through Google's web search with
    site: - the local columns and analyses the News tab does not list - and each read on its own site without
    Google: its feed (newest items) and its archive (sitemaps; used when its addresses carry headlines). At most
    16 News searches (fewer periods when there are several wordings) and 12 site searches; more than 8 in all
    run in the background, 15 s apart (a job id: job_status gives the timeline). A search already made today in
    this project is not sent again (fresh=True sends it). Each article is a result (news-N) to read:
    read_article gives the dates of the events inside it and says when a page's date is wrong. Periods with
    nothing found are said - a gap is a question. topic: default the profile's entity; language and country
    default to the profile's."""
    topic = footage_search.script_subject(topic)
    if not since:
        raise ToolError('Give since (YYYY, YYYY-MM or YYYY-MM-DD): the timeline starts there.')
    per_period = min(max(1, int(per_period or 5)), 15)
    profile = profiles.read_profile()
    language, country = language or profile.get('language'), country or profile.get('country')
    sites = [s.strip().lower().replace('https://', '').replace('http://', '').strip('/').removeprefix('www.')
             for s in (sites if sites is not None else profile.get('outlets') or []) if s and s.strip()]
    first, last, _ = news_periods.period(since, until)
    wordings, periods, site_runs = timeline_search.plan(topic, also, sites, first, last)
    asked = dict(query=topic, since=since, until=until, per_period=per_period, language=language, country=country,
                 also=list(also or []) or None, sites=sites or None, fresh=fresh or None)
    count = len(periods) * len(wordings) + len(site_runs)
    if count > IN_THE_BACKGROUND:
        job = jobs.start_job([], _job, topic, wordings, periods, site_runs, per_period, language, country, asked,
                             fresh, what='timeline(%r, since=%r)' % (topic, since))
        return ('Started %s: the timeline of %r takes %d searches (%d period(s) x %d wording(s) on the News tab, %d site '
                'search(es), %d s apart, fewer when some were made today), about %d minute(s), then the outlets\' own feeds '
                'and archives. Call job_status(%r) for the result.' % (
                    job.id, topic, count, len(periods), len(wordings), len(site_runs), timeline_search.CALM_GAP,
                    max(1, round(count * (timeline_search.CALM_GAP + 5) / 60.0)), job.id))
    result = timeline_search.run(topic, wordings, periods, site_runs, per_period, language, country, fresh=fresh)
    return '\n'.join(_lines(topic, wordings, site_runs, first, last, asked, result))
