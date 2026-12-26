"""A company's icon when Wikimedia has none: the icons its own site names (web app manifest, apple-touch-icon,
rel=icon with sizes, an SVG icon) and its app's icon on Apple's App Store (the public iTunes Search API, matched by
the seller's name). Plain requests through the guard; the largest picture first."""

import io
import json
import re
from urllib.parse import quote, urljoin

from cuttings.mcp_server import imaging, safety, state
from cuttings.media import timed_words
from cuttings.research import stocks

LINK_TAG = re.compile(r'<link\b[^>]*>', re.I)
MAX_BYTES = 4 * 1024 * 1024
APP_SEARCH = 'https://itunes.apple.com/search?entity=software&limit=10&term=%s'


def _attribute(tag, name):
    found = re.search(r'\b%s\s*=\s*["\']([^"\']*)' % name, tag, re.I)
    return found.group(1).strip() if found else ''


def _side(sizes):
    """The largest side named in a sizes attribute ('180x180', '16x16 32x32'), 0 when none ('any' for an SVG)."""
    found = [int(a) for a, b in re.findall(r'(\d+)\s*[xX]\s*(\d+)', sizes or '')]
    return max(found) if found else 0


def page_icons(html, base):
    """([(address, side, how)], manifest address or None) of the icons a home page names."""
    icons, manifest = [], None
    for tag in LINK_TAG.findall(html or ''):
        rel = _attribute(tag, 'rel').lower()
        href = _attribute(tag, 'href').replace('&amp;', '&')
        if not href or href.startswith('data:'):
            continue
        address = urljoin(base, href)
        if 'manifest' in rel:
            manifest = address
        elif 'icon' in rel.split() or 'apple-touch-icon' in rel or 'shortcut' in rel:
            svg = address.lower().split('?')[0].endswith('.svg') or 'svg' in _attribute(tag, 'type').lower()
            side = 10000 if svg else _side(_attribute(tag, 'sizes')) or (180 if 'apple-touch-icon' in rel else 16)
            icons.append((address, side, 'its site (%s%s)' % (rel, ', SVG' if svg else '')))
    return icons, manifest


def manifest_icons(data, base):
    """[(address, side, how)] of a web app manifest's icons."""
    try:
        listed = json.loads(data.decode('utf-8', 'replace') if isinstance(data, bytes) else data or '{}').get('icons') or []
    except (ValueError, AttributeError):
        return []
    return [(urljoin(base, i['src']), _side(i.get('sizes')), "its site's app manifest")
            for i in listed if isinstance(i, dict) and i.get('src') and not str(i['src']).startswith('data:')]


def get(address, timeout=15):
    if safety.url_problem(address):
        return b''
    try:
        return state.session.images.open_url(address, None, timeout, retries=1).read(MAX_BYTES)
    except Exception:
        return b''


def site_icons(site):
    """[(address, side, how)] of the icons site names, largest first (an SVG first of all)."""
    base = site if site.startswith('http') else 'https://%s/' % site
    icons, manifest = page_icons(get(base).decode('utf-8', 'replace'), base)
    if manifest:
        icons += manifest_icons(get(manifest), manifest)
    icons.append((urljoin(base, '/apple-touch-icon.png'), 180, 'its site (apple-touch-icon)'))
    seen, found = set(), []
    for icon in sorted(icons, key=lambda i: -i[1]):
        if icon[0] not in seen:
            seen.add(icon[0])
            found.append(icon)
    return found


def own_name(text):
    """A seller's or an app's name as the company's own: folded words without a legal form ('Intel Corporation',
    'Apple Inc.' -> 'intel', 'apple'); an app's name only up to its tagline ('Altibbi - Doctor online' -> 'altibbi')."""
    text = re.split(r'\s+[-–—|:]\s+|:\s', text or '')[0]
    return ' '.join(w for w in re.findall(r'\w+', timed_words.fold(text)) if w not in stocks.LEGAL_WORDS)


STORE_WORDS = ('', ' app', ' store', ' official', ' official app')


def app_icon(company):
    """(address of a 1024 px icon, app name, seller) of the company's own app that carries its name - sold by the
    company itself (its name, give or take a legal form: not 'The Intel Syndicate' for Intel) and named as the
    company ('Altibbi', 'Apple Store'; not Pages for Apple: another product's icon is not the company's mark) - the
    most rated, or None."""
    try:
        results = json.loads(get(APP_SEARCH % quote(company)).decode('utf-8', 'replace') or '{}').get('results') or []
    except ValueError:
        return None
    wanted = own_name(company)
    if not wanted:
        return None
    own = [r for r in results if own_name(r.get('sellerName') or r.get('artistName')) == wanted
           and own_name(r.get('trackName')) in [wanted + word for word in STORE_WORDS]]
    if not own:
        return None
    best = max(own, key=lambda r: r.get('userRatingCount') or 0)
    address = best.get('artworkUrl512') or ''
    if not address:
        return None
    return re.sub(r'/\d+x\d+bb\.(jpg|png)$', '/1024x1024bb.png', address), best.get('trackName'), best.get('sellerName')


def picture(address):
    """(PIL picture, raw bytes) of an icon's address, or (None, bytes) when it is no raster picture (an SVG)."""
    data = get(address)
    if not data:
        return None, b''
    try:
        found = imaging.open_image(io.BytesIO(data))
        found.load()
        return found, data
    except Exception:
        return None, data
