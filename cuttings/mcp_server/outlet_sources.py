"""An outlet's own pages about a topic, read from the outlet's site without Google: its feeds (the newest items)
and its sitemaps (its archive), as research/outlet_archive.py detects them on each site. Plain requests through
the guard, a second apart, a few per outlet; nothing is sent to a search engine, so this works while Google is
paused or waits on a CAPTCHA. The results are news results (news-N) like the searches' ones."""

import time
from urllib.error import HTTPError

from cuttings.mcp_server import formatting, privacy, safety, state
from cuttings.research import outlet_archive, publisher_feeds, topic_match

GAP = 1.0               # seconds between two requests to one outlet
MOST_FEEDS = 2
MOST_SITEMAPS = 3       # sitemaps named by robots.txt (or the usual address) read
MOST_CHILDREN = 30      # sitemaps of an index read (years, sections)
SECONDS = 90            # reading one outlet stops after this long
MOST_FOUND = 30         # pages kept per outlet
USUAL_SITEMAPS = ('/sitemap.xml', '/sitemap_index.xml')
MAX_BYTES = 8 * 1024 * 1024     # a large sitemap is read up to this (its whole entries are kept)
REFUSED = b'<!DOCTYPE html><!-- refused -->'


class _Site(object):
    """Requests to one outlet, a second apart, stopped when cancelled."""

    def __init__(self, site, cancelled):
        self.base, self.cancelled, self.last, self.asked = 'https://%s' % site, cancelled, 0.0, 0
        self.started = time.time()

    def over(self):
        return self.cancelled() or time.time() - self.started > SECONDS

    def get(self, address, timeout=12):
        if self.cancelled():
            return b''
        wait = self.last + GAP - time.time()
        if wait > 0:
            time.sleep(wait)
        self.last, self.asked = time.time(), self.asked + 1
        return fetch(address if address.startswith('http') else self.base + address, timeout)


def fetch(address, timeout=12):
    """The body at a public address through the guard; REFUSED for 401/403/429/503 (a bot check or a refusal:
    said as such, never tried past); b'' when it could not be read."""
    if safety.url_problem(address):
        return b''
    try:
        return state.session.images.open_url(address, None, timeout, retries=1).read(MAX_BYTES)
    except HTTPError as e:
        return REFUSED if e.code in (401, 403, 429, 503) else b''
    except Exception:
        return b''


def _feeds(site):
    home = site.get('/').decode('utf-8', 'replace')
    found = []
    for feed in publisher_feeds.feed_links(home, site.base + '/')[:MOST_FEEDS]:
        found += outlet_archive.entries(site.get(feed))
    if not found:                      # the home page names none: the usual addresses, until one answers
        for path in publisher_feeds.USUAL:
            found = outlet_archive.entries(site.get(path, timeout=6))
            if found:
                break
    return found


def _archive(site, first, last):
    """(entries, sitemaps read, how it ended: '' | 'headless' | 'refused'): the sitemaps' entries for
    first..last. A sitemap whose addresses carry no headline is left after one look; one answered by a web page
    (a bot check) is not tried again."""
    named = outlet_archive.sitemaps_named(site.get('/robots.txt').decode('utf-8', 'replace'))
    named = [a for a in named if not outlet_archive.NOT_ARTICLES.search(a.rsplit('/', 1)[-1])]
    found, read, ended = [], 0, ''
    for address in (named or list(USUAL_SITEMAPS))[:MOST_SITEMAPS]:
        data = site.get(address)
        if outlet_archive.refused(data):
            ended = ended or 'refused'
            continue
        listed = outlet_archive.children(data)
        parts = outlet_archive.pick_children(listed, first, last, MOST_CHILDREN) if listed else None
        for part in ([None] if parts is None else parts):
            if site.over():
                ended = ended or 'time'
                break
            batch = outlet_archive.entries(data if part is None else site.get(part))
            read += 1
            if outlet_archive.headless(batch):
                ended = 'headless'
                break
            found += batch
    return found, read, '' if found and ended != 'time' else ended


def listed(site, first, last, cancelled=lambda: False):
    """[(title, address)] of what site's feeds and sitemaps list for first..last (an archive entry's title can be
    the headline its address carries)."""
    reader = _Site(site, cancelled)
    found = _feeds(reader) + _archive(reader, first, last)[0]
    return [(e['title'], e['address']) for e in found
            if e['title'] and (not e['date'] or outlet_archive.in_range(e['date'], first, last))]


def read(site, first, last, topics, cancelled=lambda: False):
    """([news records], one line saying what the site offered) for the pages of site dated in first..last whose
    title (or the headline its address carries) names a topic (topics: each wording's key words; the words
    nearly every headline of the site names count for little); the best MOST_FOUND are kept, oldest first."""
    reader = _Site(site, cancelled)
    feed = _feeds(reader)
    archive, sitemaps, ended = _archive(reader, first, last)
    common = topic_match.common_words(topics, [e['title'] for e in feed + archive])
    scored, seen = [], set()
    for entry, how in [(e, 'feed') for e in feed] + [(e, 'archive') for e in archive]:
        if entry['address'] in seen or not entry['title'] or not outlet_archive.in_range(entry['date'], first, last):
            continue
        score = topic_match.best_score(topics, entry['title'], common)
        if score:
            seen.add(entry['address'])
            scored.append((-score, len(scored), entry, how))
    best = sorted(sorted(scored)[:MOST_FOUND], key=lambda s: s[2]['date'] or '')
    found = [_record(site, entry, how) for _, _, entry, how in best]
    said = []
    said.append('feed %d item(s)' % len(feed) if feed else 'no feed found')
    if common:
        said.append('%s named by most of its headlines (not enough alone)' % ', '.join(sorted(common)))
    if len(scored) > len(found):
        said.append('%d on the topic, the %d naming most of it kept' % (len(scored), len(found)))
    if archive:
        said.append('archive %d address(es) in %d sitemap(s)%s' % (
            len(archive), sitemaps, ' (stopped after %d s)' % SECONDS if ended == 'time' else ''))
    elif ended == 'headless':
        said.append('archive: its addresses carry no headline (not read further)')
    elif ended == 'refused':
        said.append('archive: refused to a plain request (a bot check page)')
    else:
        said.append('no archive (sitemap) found for the period')
    return found, '%s: %s; %d on the topic in the period' % (site, ', '.join(said), len(found))


def _record(site, entry, how):
    date = entry['date'] or ''
    record = {'type': 'news', 'title': formatting.short(entry['title'], 200), 'link': entry['address'],
              'url': entry['address'], 'source': site, 'site': site,
              'published': date + ' 00:00 UTC' if len(date) == 10 else date,
              'found_by': '%s of %s' % (how, site)}
    if entry.get('title_from') == 'address':
        record['title_from'] = 'address'           # the words of its address: read_article gives the headline
    if entry.get('date_from') == 'last change':
        record['date_from'] = 'last change'        # the sitemap's last change of the page, not when it was written
    record['do_not_show'] = privacy.record_flags(record)
    state.session.new_id('news', record)
    return record
