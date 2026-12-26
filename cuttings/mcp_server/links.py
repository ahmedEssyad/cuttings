"""Google's redirect links: looked up once, patiently, in the background."""

import time as _time

from mcp.server.mcpserver.exceptions import ToolError
from selenium.common.exceptions import WebDriverException

from cuttings.browser import google_lane
from cuttings.mcp_server import article_routes, jobs, result_store, safety, state
from cuttings.media import timed_words
from cuttings.search import google_links


# ------------------------------------------------------------------ real addresses of Google links
MAX_LINK_WAIT = 60   # seconds; Google's waiting page grows with each link (3, 5, 9, 18, 35 s ...)


def _link_key(record):
    return 'link' if record.get('type') == 'news' else 'url'


def google_link(link, cancel=None, max_wait=None, tool=None):
    """(address, why) for a Google redirect link, looked up in the Google lane: inside the Google browser
    (as a click, stopped once the destination answers) or, without it, by a plain request. why is '' when
    the address was found, else why not (the link itself is returned)."""
    max_wait = MAX_LINK_WAIT if max_wait is None else max_wait
    google = state.session.google
    try:
        with state.session.lane.turn('lookup', link, tool, google.captcha_solved if google else state.session._captcha_solved) as turn:
            if google is not None:
                turn.via = 'google browser'
                with google.thread_lock:
                    try:
                        real, outcome = google.resolve(google.attach(), link, max_wait, cancel, turn)
                    except WebDriverException:     # Chrome did not answer (a renderer timeout): not reached
                        real, outcome = link, 'failed'
                    google.touch()
            else:
                turn.via = 'direct request'
                real, waited = google_links.resolve_patiently(link, state.session.download_proxy(), cancel, max_wait)
                outcome = 'ok' if not google_links.is_google_link(real) else 'slowed' if waited or real == link else 'failed'
            turn.outcome = outcome
            if outcome == 'captcha':
                raise google_lane.GoogleCaptcha()
    except google_lane.GoogleCaptcha:
        if google is not None and state.session.mode != 'hidden':
            google.show()
        return link, ('CAPTCHA shown by Google: its window is in front and stays open, tell the user to solve it there')
    except google_lane.GooglePaused as paused:
        return link, paused.message()
    if outcome == 'ok' and not safety.url_problem(real):
        return real, ''
    if outcome == 'slowed':
        return link, ('Google started making each link lookup wait longer (its sign that they come too fast): '
                      'lookups pause for %d minutes, until %s' % (google_lane.SLOW_SECONDS // 60, _time.strftime(
                          '%H:%M', _time.localtime(_time.time() + google_lane.SLOW_SECONDS))))
    return link, 'the lookup did not reach the destination'


LOOKUP_WAIT = 150      # seconds an opening waits for the background lookup that holds its link


def record_of(link):
    """The result (of this session) whose address is or was the Google link, or None."""
    return next((r for r in list(state.session.results.values())
                 if link in (r.get('link'), r.get('url'), r.get('google_link'))), None)


def looked_up(link, cancel=None, tool=None, most=LOOKUP_WAIT):
    """(address, why) for a Google link about to be opened. The background lookup after a search holds the
    lookups (one at a time): wait for it - its answer for this link is taken the moment it has it - then look
    it up here; when Google makes it wait, the publisher's own feed and archive."""
    record = record_of(link)

    def found():
        address = record.get(_link_key(record)) if record else None
        return address if address and not google_links.is_google_link(address) else None
    started = _time.time()
    while not state.session.resolve_lock.acquire(timeout=1):
        if found() or (cancel is not None and cancel.is_set()) or _time.time() - started > most:
            break
    else:
        try:
            real, why = (found(), '') if found() else google_link(link, cancel, tool=tool)
        finally:
            state.session.resolve_lock.release()
        if not why:
            return real, ''
        if record is not None and other_route(record):
            return record['link'], ''
        return link, why
    if found():
        return found(), ''
    real, why = google_link(link, cancel, tool=tool)
    if why and record is not None and other_route(record):
        return record['link'], ''
    return real, why


def other_route(record):
    """When Google's link of a news result cannot be followed now: its address from the publisher's own
    feed, set on the record. True when found."""
    if record.get('type') != 'news' or not google_links.is_google_link(record.get('link')):
        return False
    address, _ = article_routes.find(record)
    if not address:
        return False
    record.setdefault('google_link', record['link'])
    record['link'], record['address_from'] = address, "the publisher's feed"
    return True


def _resolve_job(job, records):
    """Look up the real addresses of results that are still Google links, one at a time, waiting
    as long as Google's waiting page asks. Stops when Google asks for more than MAX_LINK_WAIT."""
    with state.session.resolve_lock:
        for position, record in enumerate(records, 1):
            key = _link_key(record)
            if job.cancel.is_set():
                break
            if not google_links.is_google_link(record.get(key)):
                job.lines.append('%s: %s' % (record['id'], record.get(key)))
                continue
            job.progress = '%s: looking up its address (%d of %d; Google makes each one wait longer)' % (
                record['id'], position, len(records))
            real, why = google_link(record.get('google_link') or record[key], job.cancel, tool='address lookup')
            if not why:
                record[key] = real
                job.lines.append('%s: %s' % (record['id'], real))
                continue
            if job.cancel.is_set():
                break
            # Google makes the lookups wait: the articles are looked for in their publishers' own feeds
            rest = []
            for later in records[position - 1:]:
                job.progress = '%s: looking in its publisher\'s feed' % later['id']
                if not other_route(later):
                    rest.append(later['id'])
                else:
                    job.lines.append('%s: %s (found in the publisher\'s feed)' % (later['id'], later[_link_key(later)]))
            if rest:
                job.lines.append('Not looked up: %s - %s. Opening them later (read_article, screenshot, download) '
                                 'looks them up then.' % (', '.join(rest), why))
            break
    result_store.keep(records)     # the addresses found, for the cards and for a later run
    return None


def look_up_links(records):
    """A background job for the results whose address is still a Google link, or None."""
    waiting = [r for r in records if google_links.is_google_link(r.get(_link_key(r)))]
    if not waiting:
        return None
    try:
        return jobs.start_job([r['id'] for r in waiting], _resolve_job, waiting)
    except ToolError:
        return None  # too many jobs: the links stay Google's; opening them still works


def link_text(record, job):
    url = record.get(_link_key(record))
    if not google_links.is_google_link(url):
        return url
    return '(address being looked up: %s)' % job.id if job else '(address via Google)'


def merge_duplicates(results):
    """The same video found more than once (the same clip on YouTube, Facebook and Instagram): one row,
    preferring one with a real address, with the other sites noted."""
    groups, order = {}, []
    for result in results:
        title = timed_words.fold(result.get('title'))
        url = (result.get('url') or '').split('#')[0].rstrip('/') if not google_links.is_google_link(result.get('url')) else ''
        key = ('t', title[:60]) if len(title) >= 20 else ('u', url or id(result))
        if url and ('u', url) in groups:
            key = ('u', url)
        if key not in groups:
            groups[key] = []
            order.append(key)
            if url:
                groups[('u', url)] = groups[key]
        groups[key].append(result)
    merged = []
    for key in order:
        group = groups[key]
        best = next((r for r in group if not google_links.is_google_link(r.get('url'))), group[0])
        others = sorted(set(r.get('site') or '' for r in group if r is not best) - {'', best.get('site') or ''})
        best = dict(best, also_on=others, copies=len(group))
        merged.append(best)
    return merged
