"""Wikimedia Commons and Wikidata: freely licensed pictures with their exact licence and author, and
companies' logos (rendered from their SVG as transparent PNGs by Commons itself)."""

import html
import re
from urllib.parse import quote, urlencode

from cuttings.media import timed_words

COMMONS_API = 'https://commons.wikimedia.org/w/api.php?'
WIKIDATA_API = 'https://www.wikidata.org/w/api.php?'
ENTITY_URL = 'https://www.wikidata.org/wiki/Special:EntityData/%s.json'
FILE_PAGE = 'https://commons.wikimedia.org/wiki/%s'
KINDS = {'photo': 'filetype:bitmap', 'drawing': 'filetype:drawing', 'any': ''}
LOGO = 'P154'  # Wikidata: logo image
ICON = 'P8972'  # Wikidata: small logo or icon (the square mark)


def plain(value):
    """Text from Commons' HTML metadata ('<a href=...>Anders Eidesvik</a>' -> 'Anders Eidesvik')."""
    text = re.sub(r'<[^>]+>', ' ', value or '')
    return re.sub(r'\s+', ' ', html.unescape(text)).strip()


def search_url(query, kind='photo', limit=12, thumb_width=400):
    return COMMONS_API + urlencode({
        'action': 'query', 'format': 'json', 'generator': 'search', 'gsrnamespace': 6, 'gsrlimit': limit,
        'gsrsearch': ('%s %s' % (query, KINDS.get(kind, ''))).strip(), 'prop': 'imageinfo',
        'iiprop': 'url|size|mime|extmetadata', 'iiurlwidth': thumb_width})


BUSY = ('cirrussearch-too-busy-error', 'maxlag', 'ratelimited')


def busy(answer):
    """True when a Wikimedia API answer is its 'too busy' (search load shed, lag, rate limit), not a result."""
    return ((answer or {}).get('error') or {}).get('code') in BUSY


def file_url(title, width):
    """Information about one Commons file; width: the size Commons renders it at (an SVG becomes a PNG)."""
    return COMMONS_API + urlencode({'action': 'query', 'format': 'json', 'titles': title, 'prop': 'imageinfo',
                                    'iiprop': 'url|size|mime|extmetadata', 'iiurlwidth': width})


def files(data):
    """[{title, url, page, thumb, width, height, mime, license, license_url, author, credit, description,
    attribution_required, date}] from a Commons API reply, in search rank order."""
    pages = sorted(((data or {}).get('query') or {}).get('pages', {}).values(), key=lambda p: p.get('index', 0))
    found = []
    for page in pages:
        info = (page.get('imageinfo') or [{}])[0]
        meta = info.get('extmetadata') or {}
        value = lambda key: plain((meta.get(key) or {}).get('value'))
        if not info.get('url'):
            continue
        found.append({'title': page.get('title', ''), 'url': info['url'], 'page': info.get('descriptionurl') or
                      FILE_PAGE % quote(page.get('title', '').replace(' ', '_')), 'thumb': info.get('thumburl'),
                      'width': info.get('width'), 'height': info.get('height'), 'mime': info.get('mime', ''),
                      'license': value('LicenseShortName') or value('UsageTerms'), 'license_url': value('LicenseUrl'),
                      'author': value('Artist')[:200], 'credit': value('Credit')[:200],
                      'description': value('ImageDescription')[:300], 'date': value('DateTimeOriginal')[:40],
                      'attribution_required': value('AttributionRequired') == 'true',
                      'restrictions': value('Restrictions')})
    return found


def licence_text(item):
    """'CC BY-SA 4.0 - by Anders Eidesvik (attribution required) https://creativecommons...'"""
    parts = [item.get('license') or 'licence not stated']
    if item.get('author'):
        parts.append('by %s' % item['author'])
    text = ' - '.join(parts)
    if item.get('attribution_required'):
        text += ' (attribution required)'
    if item.get('restrictions'):
        text += ' [restrictions: %s]' % item['restrictions']
    if item.get('license_url'):
        text += ' ' + item['license_url']
    return text


def entity_search_url(name, language='en'):
    return WIKIDATA_API + urlencode({'action': 'wbsearchentities', 'search': name, 'language': language,
                                     'uselang': language, 'format': 'json', 'limit': 5, 'type': 'item'})


def candidates(data):
    """[(id, label, description)] from a Wikidata search."""
    return [(r.get('id'), r.get('label') or '', r.get('description') or '') for r in (data or {}).get('search') or []]


def logo_files(entity, kind=LOGO):
    """Commons file names of an entity's logos (preferred first, then the most recent); kind=ICON: its small
    logos or icons."""
    claims = ((entity or {}).get('claims') or {}).get(kind) or []
    ranked = sorted(claims, key=lambda c: {'preferred': 0, 'normal': 1}.get(c.get('rank'), 2))
    names = []
    for claim in ranked:
        value = ((claim.get('mainsnak') or {}).get('datavalue') or {}).get('value')
        if isinstance(value, str) and value not in names:
            names.append(value)
    return names


def label(entity, language='en'):
    labels = (entity or {}).get('labels') or {}
    return (labels.get(language) or labels.get('en') or {}).get('value', '')


# ------------------------------------------------------------------ what Wikidata says about an entity
WEBSITE, YOUTUBE_CHANNEL, X_USERNAME, EXCHANGE, TICKER, COLOUR, CIK = 'P856', 'P2397', 'P2002', 'P414', 'P249', 'P465', 'P5531'


def description(entity, language='en'):
    """What Wikidata says the entity is ("village in Indonesia")."""
    said = (entity or {}).get('descriptions') or {}
    return (said.get(language) or said.get('en') or next(iter(said.values()), None) or {}).get('value') or ''


def called(entity, names):
    """True when one of names is a name the entity has on Wikidata, in any language."""
    known = [v.get('value') for v in ((entity or {}).get('labels') or {}).values()] + [
        a.get('value') for every in ((entity or {}).get('aliases') or {}).values() for a in every]
    return bool(set(timed_words.fold(n) for n in names if n) & set(timed_words.fold(k) for k in known if k))


def _values(entity, prop):
    """The claim values of a property, preferred rank first, deprecated left out."""
    claims = ((entity or {}).get('claims') or {}).get(prop) or []
    ranked = sorted((c for c in claims if c.get('rank') != 'deprecated'),
                    key=lambda c: {'preferred': 0, 'normal': 1}.get(c.get('rank'), 2))
    return [(c, ((c.get('mainsnak') or {}).get('datavalue') or {}).get('value')) for c in ranked]


def entity_facts(entity, languages=('en',)):
    """{'id', 'name', 'aliases', 'websites', 'domains', 'youtube_channels', 'x', 'tickers', 'colours', 'cik'}"""
    from urllib.parse import urlparse
    labels, aliases = (entity or {}).get('labels') or {}, (entity or {}).get('aliases') or {}
    names = []
    for language in list(languages) + ['en']:
        for value in [(labels.get(language) or {}).get('value')] + [a.get('value') for a in aliases.get(language) or []]:
            if value and len(value) >= 2 and value not in names:
                names.append(value)
    websites = [v for _, v in _values(entity, WEBSITE) if isinstance(v, str)]
    domains = []
    for site in websites:
        host = (urlparse(site).hostname or '').lower()
        host = host[4:] if host.startswith('www.') else host
        if host and host not in domains:
            domains.append(host)
    tickers = []
    for claim, _ in _values(entity, EXCHANGE):
        for qualifier in (claim.get('qualifiers') or {}).get(TICKER) or []:
            value = (qualifier.get('datavalue') or {}).get('value')
            if isinstance(value, str) and value not in tickers:
                tickers.append(value)
    return {'id': (entity or {}).get('id'), 'name': names[0] if names else '', 'aliases': names[1:12],
            'websites': websites, 'domains': domains,
            'youtube_channels': [v for _, v in _values(entity, YOUTUBE_CHANNEL) if isinstance(v, str)],
            'x': [v for _, v in _values(entity, X_USERNAME) if isinstance(v, str)],
            'tickers': tickers,
            'colours': ['#' + v.lower().lstrip('#') for _, v in _values(entity, COLOUR) if isinstance(v, str)],
            'cik': next((v for _, v in _values(entity, CIK) if isinstance(v, str)), None)}


# The people who lead an entity, whatever kind it is: a company, a country, a team, an institution.
PEOPLE = {'P169': 'chief executive officer', 'P488': 'chairperson', 'P35': 'head of state', 'P6': 'head of government',
          'P1037': 'director / manager', 'P286': 'head coach', 'P112': 'founder'}
START, END = 'P580', 'P582'


def _time(qualifiers, prop):
    for q in (qualifiers or {}).get(prop) or []:
        value = ((q.get('datavalue') or {}).get('value') or {}).get('time') if isinstance((q.get('datavalue') or {}).get('value'), dict) else None
        if value:
            return value.lstrip('+')[:10].replace('-00', '-01')
    return None


def people(entity):
    """[{'id', 'role', 'start', 'end'}] of the entity's leaders on Wikidata (deprecated statements left out)."""
    found = []
    for prop, role in PEOPLE.items():
        for claim, value in _values(entity, prop):
            if isinstance(value, dict) and value.get('id'):
                found.append({'id': value['id'], 'role': role, 'start': _time(claim.get('qualifiers'), START),
                              'end': _time(claim.get('qualifiers'), END)})
    return found


POSITION_HELD = 'P39'


def positions_held(entity):
    """[{'id', 'start', 'end'}] of the offices a person held (P39 with its start and end), deprecated left out."""
    return [{'id': value['id'], 'start': _time(claim.get('qualifiers'), START), 'end': _time(claim.get('qualifiers'), END)}
            for claim, value in _values(entity, POSITION_HELD) if isinstance(value, dict) and value.get('id')]


PRODUCTS, BRAND = 'P1056', 'P1716'


def product_ids(entity):
    """Ids of what Wikidata lists as the entity's products (P1056) and brands (P1716)."""
    return [v['id'] for prop in (PRODUCTS, BRAND) for _, v in _values(entity, prop) if isinstance(v, dict) and v.get('id')]


def product_names(ids, data, language='en'):
    """The named products among them: "iPhone", "HomePod", "Apple Watch" - not kinds of things ("smartphone",
    "software", "consumer electronics"), which Wikidata lists too and which are written in lower case."""
    entities = (data or {}).get('entities') or {}
    names = []
    for item in ids:
        name = label(entities.get(item) or {}, language) or label(entities.get(item) or {}, 'en')
        if name and any(ch.isupper() for ch in name) and name not in names:
            names.append(name)
    return names


def labels_url(ids, language='en'):
    return WIKIDATA_API + urlencode({'action': 'wbgetentities', 'ids': '|'.join(ids[:50]), 'props': 'labels',
                                     'languages': '%s|en' % language, 'format': 'json'})


def name_people(found, data, language='en'):
    """found (from people()) with names from a wbgetentities reply; 'current' when the role has no end date
    (and is the latest start for that role)."""
    entities = (data or {}).get('entities') or {}
    named = []
    for person in found:
        name = label(entities.get(person['id']) or {}, language)
        if name:
            named.append(dict(person, name=name, current=not person['end']))
    for role in set(p['role'] for p in named):
        current = [p for p in named if p['role'] == role and p['current'] and p['role'] != 'founder']
        latest = max((p['start'] or '' for p in current), default='')
        for p in current:
            p['current'] = (p['start'] or '') == latest
    return named
