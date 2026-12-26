"""Sites that never let the tool in (HTTP 401/403 or a rate limit, in a visible window too, with no check to solve
and no login): remembered for every project on this computer (<projects>/.refused_sites.json) for DAYS, so the
next read skips them at once and another outlet is read instead. fresh=True on read_article tries one again.
By host, not domain (cotton.senate.gov refusing is not banks.senate.gov refusing); skipped only once refused TIMES
(POLITICO answered one 403 minutes after a read worked); a page of it read since clears it."""

import datetime
import json
import os
import threading

from cuttings.mcp_server import safety, state, transcripts
from cuttings.search import google_links

FILE = '.refused_sites.json'
DAYS = 7
TIMES = 2       # refusals before a host is skipped
_lock = threading.Lock()


def _path():
    return os.path.join(state.session.projects, FILE)


def _load():
    try:
        with open(_path(), encoding='utf-8') as f:
            kept = json.load(f)
        return kept if isinstance(kept, dict) else {}
    except (OSError, ValueError):
        return {}


def site_of(url):
    if not url or google_links.is_google_link(url):
        return None
    try:
        host = safety.host_of(url).lower()
    except Exception:
        return None
    return host[4:] if host.startswith('www.') else host or None


def remember(url, reason, outlet=None):
    """Record that url's site refused the tool (reason: what it answered)."""
    site = site_of(url)
    if not site:
        return
    with _lock:
        kept = _load()
        entry = kept.get(site) or {'outlets': []}
        entry.update(reason=reason, when=datetime.date.today().isoformat(), count=entry.get('count', 0) + 1)
        if outlet and outlet.strip().lower() not in entry['outlets']:
            entry['outlets'].append(outlet.strip().lower())
        kept[site] = entry
        _write(kept)


def _write(kept):
    try:
        transcripts.write_text(_path(), json.dumps(kept, ensure_ascii=False, indent=1))
    except OSError:
        pass


def forget(url):
    """A page of the host was read: it lets the tool in (again)."""
    site = site_of(url)
    if site and site in _load():
        with _lock:
            kept = _load()
            kept.pop(site, None)
            _write(kept)


def add_outlet(url, outlet):
    """The outlet's name too, for results that carry only it (a news result's Google link)."""
    site = site_of(url)
    if site and outlet and site in _load():
        remember(url, _load()[site].get('reason'), outlet)


def known(url=None, outlet=None, today=None):
    """(host, entry) of a host that refused TIMES, the last within DAYS, for this address or outlet name, or None."""
    today = today or datetime.date.today()
    site = site_of(url)
    name = (outlet or '').strip().lower()
    for kept_site, entry in _load().items():
        try:
            age = (today - datetime.date.fromisoformat(entry.get('when'))).days
        except (TypeError, ValueError):
            continue
        if age > DAYS or entry.get('count', 0) < TIMES:
            continue
        if (site and site == kept_site) or (name and name in entry.get('outlets', [])):
            return kept_site, entry
    return None


def of_record(record):
    """known() for a search result (its address, or its outlet's name)."""
    if not record:
        return None
    return known(record.get('link') or record.get('url') or record.get('page'),
                 record.get('source') or record.get('site'))


def skipped(found):
    """The message for a site skipped because it refused before - worded as a refusal, so another outlet is read."""
    site, entry = found
    return ('Skipped: %s refused the tool %d times, last on %s (%s), in a visible window too, with nothing there for the user to do; '
            'such sites are skipped for %d days. Use another outlet (fresh=True on read_article tries it again).'
            % (site, entry.get('count', 0), entry.get('when'), entry.get('reason') or 'refused', DAYS))


# ------------------------------------------------------------------ outlets that showed a paywall
PAYWALLS = '.paywalled_sites.json'
PAYWALL_DAYS = 30


def paywall(url, outlet=None):
    """read_article met a paywall on url's host (outlet: its name in news results)."""
    host = site_of(url)
    if not host:
        return
    with _lock:
        path = os.path.join(state.session.projects, PAYWALLS)
        try:
            with open(path, encoding='utf-8') as f:
                kept = json.load(f)
        except (OSError, ValueError):
            kept = {}
        entry = kept.get(host) or {'outlets': []}
        entry['when'] = datetime.date.today().isoformat()
        if outlet and outlet.strip().lower() not in entry['outlets']:
            entry['outlets'].append(outlet.strip().lower())
        kept[host] = entry
        try:
            transcripts.write_text(path, json.dumps(kept, ensure_ascii=False, indent=1))
        except OSError:
            pass


def paywalled(record, today=None):
    """The host of a news result's outlet when it showed a paywall to read_article within PAYWALL_DAYS, or None."""
    today = today or datetime.date.today()
    try:
        with open(os.path.join(state.session.projects, PAYWALLS), encoding='utf-8') as f:
            kept = json.load(f)
    except (OSError, ValueError):
        return None
    host = site_of(record.get('link') or record.get('url'))
    name = (record.get('source') or '').strip().lower()
    for kept_host, entry in kept.items():
        try:
            fresh = (today - datetime.date.fromisoformat(entry.get('when'))).days <= PAYWALL_DAYS
        except (TypeError, ValueError):
            continue
        if fresh and ((host and host == kept_host) or (name and name in entry.get('outlets', []))):
            return kept_host
    return None

