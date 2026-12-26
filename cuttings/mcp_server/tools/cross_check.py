"""cross_check: which sources give which figure."""

import re

from mcp.server.mcpserver.exceptions import ToolError

from cuttings.mcp_server import app, formatting, jobs, safety, searches, state
from cuttings.mcp_server.tools import pages
from cuttings.research import facts
from cuttings.search import google_links


# ------------------------------------------------------------------ checking figures, free pictures, logos
MAX_CHECK_SOURCES = 10


def _cross_check(job, claim, query, sources, language):
    """The cross-check itself (a background job by default): the result lines go into job.lines."""
    lines = job.lines if job is not None else []
    if job is not None:
        job.progress = 'searching the news'
    records = searches.news_records(query or claim, sources * 3, language=language)
    if not records:
        lines.append('No news found for %r.' % (query or claim))
        return lines
    subject = facts.subject_words(claim)
    observations, aside, read, skipped, outlets = [], {}, [], [], set()
    # articles whose real address is known first: each Google link needs a lookup, and Google makes
    # lookups wait (then pauses them) when they come in a row
    records = sorted(records, key=lambda r: google_links.is_google_link(r.get('link')))
    not_looked_up, lookup_stop = [], None
    for record in records:
        if len(read) >= sources or (job is not None and job.cancel.is_set()):
            break
        outlet = record.get('source') or safety.host_of(record.get('link'))
        if outlet.startswith('http'):
            outlet = safety.host_of(outlet)
        if outlet in outlets:
            continue
        if lookup_stop and google_links.is_google_link(record.get('link')):
            not_looked_up.append(outlet)   # it would fail the same way at once: not asked again
            continue
        outlets.add(outlet)
        if job is not None:
            job.progress = 'reading %d of %d: %s' % (len(read) + 1, sources, outlet)
        try:
            header = pages.read_article(record['id'])
        except ToolError as e:
            message = str(e)
            if 'could not be looked up now' in message:
                lookup_stop = message.split('could not be looked up now', 1)[1].strip(' ().')
                not_looked_up.append(outlet)
                continue
            skipped.append('%s (%s)' % (outlet, formatting.short(re.sub(r'https?://\S+', lambda m: safety.host_of(m.group(0)), message), 140)))
            continue
        cached = state.session.articles.get(record['link'])
        if not cached or 'Status: ok' not in header and 'Status: partial' not in header:
            status = re.search(r'Status: ([\w-]+)', header)
            skipped.append('%s (%s)' % (outlet, status.group(1) if status else 'no text'))
            continue
        read.append(outlet)
        for sentence, numbers in facts.evidence(cached[1], claim, limit=6):
            for kind, value, written in numbers:
                other = facts.about(sentence, written, subject, claim)
                if other:
                    aside.setdefault(other, set()).add(facts.money(kind, value))
                else:
                    observations.append((outlet, kind, value, written, sentence, record['link']))
    lines.append('Cross-check of %r: read %d articles (%s)%s' % (
        claim, len(read), ', '.join(read) or 'none', '; skipped: ' + ', '.join(skipped) if skipped else ''))
    if not_looked_up:
        lines.append('Not read, %d outlets whose address is a Google link (%s): %s. Run cross_check again after that, '
                     'or read_article the ones that matter then; outlets with a direct address were read first.' % (
                         len(not_looked_up), ', '.join(not_looked_up[:10]), lookup_stop or 'Google link lookups are paused'))
    groups = facts.group(observations)
    if not groups:
        lines.append('No figure about it was found in those articles (try other words for the claim, or a query).')
    else:
        lines.append('Figures about %s, most sources first (an outlet can give several: they may measure '
                     'different things - read the sentences):' % ' '.join(w.capitalize() for w in subject))
        lines.append(safety.UNTRUSTED_START % 'sentences')
        for number, g in enumerate(groups[:12], 1):
            lines.append('%d. %s - %d source%s: %s' % (number, facts.money(g['kind'], g['value']), len(g['sources']),
                                                      '' if len(g['sources']) == 1 else 's', ', '.join(g['sources'])))
            shown = set()
            for outlet, kind, value, written, sentence, url in g['items']:
                if outlet not in shown:
                    shown.add(outlet)
                    lines.append('   %s: "%s" %s' % (outlet, formatting.short(sentence, 280), url))
        lines.append(safety.UNTRUSTED_END % 'sentences')
    if aside:
        lines.append('Left out, probably about something else: %s' % '; '.join(
            '%s (%s)' % (', '.join(sorted(values)), name) for name, values in sorted(aside.items())))
    lines.append('Add what you settle on to the project notes: notes("add", "...", section="Numbers checked").')
    return lines


@app.server.tool(structured_output=False)
def cross_check(claim: str, query: str | None = None, sources: int = 6, language: str | None = None,
                background: bool = True) -> str:
    """Check a figure across sources: searches the news (query, default the claim), reads up to `sources`
    articles from different outlets (1-10), and lists each figure about the claim with the sentences and
    outlets, grouped where they agree (e.g. '$93.5 billion: CNBC, Reuters' / '$81.3 billion: Fox
    Business'). Figures that seem to be about another company ("SpaceX's $75B") are set aside.
    claim: what the number is about, e.g. 'Anthropic IPO raised'. Reading takes a minute or two, so it
    runs in the background (job_status shows the result); background=False waits for it."""
    if not facts.keywords(claim):
        raise ToolError('Say what the figure is about, e.g. "Anthropic IPO raised".')
    sources = min(max(1, int(sources or 6)), MAX_CHECK_SOURCES)
    if background:
        job = jobs.start_job([claim], _cross_check, claim, query, sources, language, what='cross_check(%r)' % claim)
        return ('Checking %r across up to %d outlets in the background as %s: job_status(%r) shows the figures '
                'when it is done (a minute or two).' % (claim, sources, job.id, job.id))
    return '\n'.join(_cross_check(None, claim, query, sources, language))
