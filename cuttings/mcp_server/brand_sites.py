"""The colours a brand's own site states: its theme colour, its style variables, the colours its styles use
most. Plain requests through the guard: the home page, its style sheets and its web app manifest."""
import json
import re
from urllib.parse import urljoin

from cuttings.media import palettes
from cuttings.mcp_server import failures, safety, state

MAX_PAGE, MAX_STYLE, MAX_STYLES = 2 * 1024 * 1024, 1500 * 1024, 5
LINK = re.compile(r'<link\b[^>]*>', re.I)


def _get(address, limit, timeout=12):
    if safety.url_problem(address):
        return ''
    try:
        return state.session.images.open_url(address, None, timeout, retries=1).read(limit).decode('utf-8', 'replace')
    except Exception:
        return ''


def _linked(html, base, rel):
    found = []
    for tag in LINK.findall(html):
        if not re.search(r'rel=["\']?[^"\'>]*\b%s\b' % rel, tag, re.I):
            continue
        href = re.search(r'href=["\']([^"\']+)', tag, re.I)
        address = urljoin(base, href.group(1).replace('&amp;', '&')) if href else None
        if address and address.startswith('http') and address not in found:
            found.append(address)
    return found


def colours(domain):
    """([{'hex', 'source', 'uses'}], note) from the site at domain: what palettes.site_colours finds in its
    home page, its first style sheets and its manifest; note says why nothing was read."""
    home = 'https://%s/' % domain.strip('/')
    html = _get(home, MAX_PAGE)
    if not html and not domain.startswith('www.'):
        home = 'https://www.%s/' % domain
        html = _get(home, MAX_PAGE)
    if not html:
        return [], '%s could not be read' % failures.site(home)
    styles = [_get(address, MAX_STYLE, 8) for address in _linked(html, home, 'stylesheet')[:MAX_STYLES]]
    manifest = None
    for address in _linked(html, home, 'manifest')[:1]:
        try:
            manifest = json.loads(_get(address, 200 * 1024, 8) or '{}')
        except ValueError:
            manifest = None
    found = palettes.site_colours(html, styles, manifest if isinstance(manifest, dict) else None)
    return found, '' if found else '%s states no colours in its page or styles' % failures.site(home)
