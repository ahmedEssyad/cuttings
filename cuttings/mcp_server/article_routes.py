"""Another way to an article when Google makes its link wait: the publisher's own feed, then its archive. A news
result has the outlet's name and the headline; the outlet's site comes from Wikidata, its feeds and news sitemap
from the site, and the item with that headline is the article; when the feeds hold it no more, the site's
sitemaps for the days around its date. Plain requests through the guard; nothing of Google."""
import datetime
import json
import re
import time
from urllib.parse import urlsplit

from cuttings.mcp_server import outlet_sources, result_store, safety, state
from cuttings.research import publisher_feeds, wiki
from cuttings.search import google_links

MAX_BYTES = 3 * 1024 * 1024
MAX_FEEDS = 6
KEEP_SECONDS = 600
_sites, _listed = {}, {}       # outlet name -> site address or None; site -> (time, items)


def get(address, timeout=12):
    if safety.url_problem(address):
        return b''
    try:
        return state.session.images.open_url(address, None, timeout, retries=1).read(MAX_BYTES)
    except Exception:
        return b''


def seen_site(name):
    """The outlet's site as the project's own results show it: another result of the same outlet whose address is
    already known (TechCabal's other headlines carry techcabal.com addresses), the commonest site, or None."""
    folded, counts = name.strip().lower(), {}
    records = list(state.session.results.values())
    try:
        records += result_store.all_records()
    except Exception:
        pass
    for record in records:
        if (record.get('source') or '').strip().lower() != folded or record.get('type') != 'news':
            continue
        for address in (record.get('link'), record.get('url')):
            if address and address.startswith('http') and not google_links.is_google_link(address):
                host = urlsplit(address).netloc
                counts[host] = counts.get(host, 0) + 1
    if not counts:
        return None
    return 'https://%s/' % max(sorted(counts), key=counts.get)


def outlet_site(name):
    """The address of an outlet's own site: from the project's other results of that outlet, else Wikidata (the
    first thing of that name that is a news outlet and has an official website), or None."""
    name = (name or '').strip()
    if not name:
        return None
    seen = None if _sites.get(name) else seen_site(name)     # results seen since may name it
    if seen:
        _sites[name] = seen
    elif name not in _sites:
        _sites[name] = None
        try:
            options = wiki.candidates(json.loads(get(wiki.entity_search_url(name)) or b'{}'))
            for entity_id, _, description in [o for o in options if publisher_feeds.is_outlet(o[2])][:3]:
                entity = (json.loads(get(wiki.ENTITY_URL % entity_id) or b'{}').get('entities') or {}).get(entity_id)
                sites = wiki.entity_facts(entity or {}).get('websites') or []
                if sites:
                    _sites[name] = sites[0]
                    break
        except ValueError:
            pass
        if _sites[name] is None and re.match(r'^([a-z0-9-]+\.)+[a-z]{2,}$', name.lower()):
            _sites[name] = 'https://%s/' % name.lower()       # the outlet is named by its site ("nwitimes.com")
    return _sites[name]


def listed_on(site):
    """[(title, address)] of what the site's feeds and news sitemap list now (kept a few minutes)."""
    kept = _listed.get(site)
    if kept and time.time() - kept[0] < KEEP_SECONDS:
        return kept[1]
    home = get(site).decode('utf-8', 'replace')
    feeds = publisher_feeds.feed_links(home, site)
    feeds += publisher_feeds.sitemap_links(get(site.rstrip('/') + '/robots.txt').decode('utf-8', 'replace'))
    found = []
    for feed in feeds[:MAX_FEEDS]:
        found += publisher_feeds.items(get(feed))
    if not found:                # the site names no feed that could be read: the usual addresses
        for path in publisher_feeds.USUAL:
            found += publisher_feeds.items(get(site.rstrip('/') + path, timeout=6))
            if found:
                break
    _listed[site] = (time.time(), found)
    return found


def days_around(published, days=3):
    """(first, last) dates around a result's date ('2026-12-16 08:00 UTC'), or the past two weeks."""
    found = re.match(r'(\d{4})-(\d{2})-(\d{2})', published or '')
    day = datetime.date(*map(int, found.groups())) if found else datetime.date.today()
    before, after = (days, days) if found else (14, 0)
    return day - datetime.timedelta(days=before), day + datetime.timedelta(days=after)


def find(record):
    """(address, '') of a news result's article on its publisher's site, or (None, why not)."""
    site = outlet_site(record.get('source'))
    if not site:
        return None, 'the site of %s is not known' % (record.get('source') or 'the outlet')
    host = safety.host_of(site)
    address = publisher_feeds.match(record.get('title'), listed_on(site))
    if not address:                 # feeds hold the newest articles only: the site's archive of those days
        first, last = days_around(record.get('published'))
        address = publisher_feeds.match(record.get('title'), outlet_sources.listed(host, first, last))
    if not address or safety.url_problem(address):
        return None, "the headline is not in %s's feeds or in its archive of those days" % host
    return address, ''
