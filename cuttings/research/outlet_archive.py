"""What an outlet's own site lists, read without a search engine (no network here): its feeds (the newest
items, with titles and dates) and its sitemaps (the archive: every address, sometimes years back). Nothing is
listed per site: what a site offers is detected - a sitemap index cut by year or section, entries with a news
title, addresses that carry the headline ("/tribune-libre/la-limitation-des-mandats-...") or only a number or a
code (then the archive says nothing of what a page is about, and is left after one look)."""

import datetime
import email.utils
import re
import xml.etree.ElementTree as ElementTree
from urllib.parse import unquote, urlparse

YEAR = re.compile(r'(?<!\d)(19[89]\d|20[0-4]\d)(?:[-_/]?(0[1-9]|1[0-2]))?(?!\d)')
PATH_DATE = re.compile(r'/(19[89]\d|20[0-4]\d)[/-](0[1-9]|1[0-2])(?:[/-](0[1-9]|[12]\d|3[01]))?(?=[/-]|$)')
NOT_ARTICLES = re.compile(r'(^|[^a-z])(tags?|authors?|categor(y|ies)|pages?|videos?|images?|attachments?|products?|'
                          r'taxonom\w*|users?|members?|terms?|topics?|static|media)([^a-z]|$)', re.I)
CODE = re.compile(r'^(?:(?=[a-f]*\d)[0-9a-f]{6,}|\d+|[a-z]{1,2}\d{3,}|(?=[a-f-]*\d)[0-9a-f-]{20,})$', re.I)
MIN_SLUG_WORDS = 3


def _local(tag):
    return tag.rsplit('}', 1)[-1].lower()


def _text(data):
    return data.decode('utf-8', 'replace') if isinstance(data, bytes) else data or ''


def _root(data):
    text = _text(data)
    if '<!ENTITY' in text:          # a document declaring entities is not read
        return None
    try:
        return ElementTree.fromstring(text.lstrip('\ufeff \r\n\t').encode('utf-8'))
    except (ElementTree.ParseError, ValueError):
        return None


BLOCK = re.compile(r'<(?:[\w-]+:)?(item|entry|url)\b[^>]*>.*?</(?:[\w-]+:)?\1>', re.S | re.I)


def _nodes(data):
    """The item / entry / url elements of a document; of a document cut short (a large sitemap read up to a
    size), those that are whole, each read on its own with its name prefixes ('news:') set aside."""
    root = _root(data)
    if root is not None:
        return [n for n in root.iter() if _local(n.tag) in ('item', 'entry', 'url')]
    text = _text(data)
    if '<!ENTITY' in text:
        return []
    nodes = []
    for block in BLOCK.finditer(text):
        try:
            nodes.append(ElementTree.fromstring(re.sub(r'<(/?)[\w-]+:', r'<\1', block.group(0)).encode('utf-8')))
        except (ElementTree.ParseError, ValueError):
            continue
    return nodes


def day_of(value):
    """YYYY-MM-DD from an ISO date ('2026-12-09T10:00:00+00:00') or a feed date ('Wed, 09 Dec 2026 10:00:00 GMT')."""
    value = (value or '').strip()
    found = re.match(r'(\d{4})-(\d{2})-(\d{2})', value)
    if found:
        return '-'.join(found.groups())
    try:
        return email.utils.parsedate_to_datetime(value).date().isoformat()
    except (TypeError, ValueError, IndexError):
        return None


def address_date(address):
    """The date an address carries ('/2024/05/12/...' -> 2024-05-12, '/2024/05/' -> 2024-05), or None."""
    found = PATH_DATE.search(urlparse(address or '').path)
    if not found:
        return None
    return '-'.join(part for part in found.groups() if part)


def slug_title(address):
    """The headline an address carries in its words ('.../la-limitation-des-mandats-ne-sera-pas-changee.html' ->
    'la limitation des mandats ne sera pas changee'), or None when its parts are numbers or codes."""
    parts = [unquote(p) for p in urlparse(address or '').path.split('/') if p]
    for part in reversed(parts[-2:]):
        part = re.sub(r'\.(html?|php|aspx?)$', '', part, flags=re.I)
        words = [w for w in re.split(r'[-_+\s]+', part) if w]
        lettered = [w for w in words if re.search(r'[^\W\d_]', w) and not CODE.match(w)]
        if len(lettered) >= MIN_SLUG_WORDS and len(lettered) >= len(words) / 2.0:
            return ' '.join(w for w in words if not CODE.match(w) or w.isdigit() and len(w) <= 4)
    return None


def entries(data):
    """[{'title', 'address', 'date' (YYYY-MM-DD or YYYY-MM or None), 'date_from' (published | address | last
    change), 'title_from' ('feed' | 'address')}] of an
    RSS or Atom feed or a sitemap; [] when it is none of them. A sitemap entry's title is its news title, else
    the words of its address (None when the address carries none). Its date: the news publication date, else
    the date in the address, else the last change of the page (lastmod)."""
    found = []
    for node in _nodes(data):
        kind = _local(node.tag)
        fields = {}
        for child in node.iter():
            name = _local(child.tag)
            value = ''.join(child.itertext()).strip()
            if name == 'link' and not value:
                value = child.get('href') or ''
            fields.setdefault(name, value)
        address = fields.get('link') or fields.get('loc') or ''
        if not address.startswith('http'):
            continue
        title, title_from = re.sub(r'\s+', ' ', fields.get('title') or '').strip(), 'feed'
        if not title and kind == 'url':
            title, title_from = slug_title(address), 'address'
        dates = [(day_of(fields.get('publication_date') or fields.get('pubdate') or fields.get('published')), 'published'),
                 (address_date(address), 'address'),
                 (day_of(fields.get('updated') or fields.get('date') or fields.get('lastmod')), 'last change')]
        published, date_from = next(((d, how) for d, how in dates if d), (None, None))
        found.append({'title': title or None, 'address': address, 'date': published, 'date_from': date_from,
                      'title_from': title_from})
    return found


def children(data):
    """[(address, lastmod day or None)] of a sitemap index; [] for anything else."""
    root = _root(data)
    if root is None or _local(root.tag) != 'sitemapindex':
        return []
    found = []
    for node in root:
        if _local(node.tag) != 'sitemap':
            continue
        fields = dict((_local(c.tag), (c.text or '').strip()) for c in node)
        if fields.get('loc', '').startswith('http'):
            found.append((fields['loc'], day_of(fields.get('lastmod'))))
    return found


def sitemaps_named(robots):
    """Every sitemap a robots.txt names."""
    return list(dict.fromkeys(re.findall(r'(?im)^\s*sitemap:\s*(\S+)', robots or '')))


def in_range(date, first, last):
    """A date (YYYY, YYYY-MM or YYYY-MM-DD) overlaps first..last (dates)."""
    if not date:
        return False
    start = date + {4: '-01-01', 7: '-01'}.get(len(date), '')
    end = date + {4: '-12-31', 7: '-28'}.get(len(date), '')
    return start[:10] <= last.isoformat() and end[:10] >= first.isoformat()


def pick_children(listed, first, last, most):
    """The sitemaps of an index worth reading for first..last, at most `most`: those for tags, authors, pages,
    pictures... left out; one named for a year (or a month) outside the range left out; one last changed before
    the range starts left out (nothing in it can be newer). Those named for a year in the range come first,
    newest first; then the others in the site's order."""
    named, others = [], []
    for address, lastmod in listed:
        name = urlparse(address).path.rsplit('/', 1)[-1]
        if NOT_ARTICLES.search(name):
            continue
        if lastmod and lastmod < first.isoformat():
            continue
        year = YEAR.search(name)
        if year:
            when = year.group(1) + ('-' + year.group(2) if year.group(2) else '')
            if in_range(when, first, last):
                named.append((when, address))
            continue
        others.append(address)
    return ([address for _, address in sorted(named, reverse=True)] + others)[:most]


SAMPLE = 10     # entries needed to judge an archive (a sitemap of the home page alone says nothing)


def headless(found):
    """An archive's entries do not say what its pages are about: of at least SAMPLE entries, under a third have a
    title."""
    return len(found) >= SAMPLE and sum(1 for e in found if e['title']) * 3 < len(found)


def refused(data):
    """A web page where a sitemap or a feed was asked: a bot check or an error page (nothing is tried past it)."""
    head = (data.decode('utf-8', 'replace') if isinstance(data, bytes) else data or '')[:600].lstrip().lower()
    return head.startswith('<!doctype html') or head.startswith('<html')


def as_date(text):
    try:
        return datetime.date(*map(int, text[:10].split('-'))) if text and len(text) >= 10 else None
    except ValueError:
        return None
