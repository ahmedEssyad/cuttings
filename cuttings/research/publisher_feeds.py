"""Finding an article on its publisher's own site from its headline: the feeds a site names, the usual
feed addresses, its news sitemap - and the item whose title is the headline. No search engine involved."""
import re
import xml.etree.ElementTree as ElementTree
from urllib.parse import urljoin

from cuttings.media import timed_words
from cuttings.research import story_footage

USUAL = ('/feed', '/rss', '/rss.xml', '/feed.xml', '/atom.xml', '/feeds/all.rss.xml', '/news/rss.xml')
MEDIA_WORDS = re.compile(r'news|newspaper|magazine|broadcast|television|tv |radio|media|journal|press|agency|'
                         r'website|publisher|publication|channel|network|daily|weekly|outlet|blog', re.I)
LINK_TAG = re.compile(r'<link\b[^>]*>', re.I)
MIN_SHARE, MIN_WORDS = 0.8, 4


def feed_links(html, base):
    """The feeds a page names (<link rel="alternate" type="application/rss+xml" ...>), as addresses."""
    found = []
    for tag in LINK_TAG.findall(html or ''):
        if not re.search(r'type=["\']application/(rss|atom)\+xml', tag, re.I):
            continue
        href = re.search(r'href=["\']([^"\']+)', tag, re.I)
        address = urljoin(base, href.group(1).replace('&amp;', '&')) if href else None
        if address and address.startswith('http') and address not in found:
            found.append(address)
    return found


def sitemap_links(robots):
    """News sitemaps named in a robots.txt."""
    found = re.findall(r'(?im)^\s*sitemap:\s*(\S+)', robots or '')
    return [address for address in found if 'news' in address.lower()]


def _local(tag):
    return tag.rsplit('}', 1)[-1].lower()


def items(data):
    """[(title, address)] of an RSS feed, an Atom feed or a news sitemap (bytes or text); [] when it is none
    of them. A document that declares entities is not read."""
    text = data.decode('utf-8', 'replace') if isinstance(data, bytes) else data or ''
    if '<!ENTITY' in text or '<!DOCTYPE' in text[:2000] and 'rss' not in text[:2000].lower():
        return []
    try:
        root = ElementTree.fromstring(text.encode('utf-8'))
    except (ElementTree.ParseError, ValueError):
        return []
    found = []
    for node in root.iter():
        if _local(node.tag) not in ('item', 'entry', 'url'):
            continue
        title = address = None
        for child in node.iter():
            name = _local(child.tag)
            if name == 'title' and title is None:
                title = ''.join(child.itertext()).strip()
            elif name in ('link', 'loc') and address is None:
                address = (child.text or '').strip() or child.get('href')
        if title and address and address.startswith('http'):
            found.append((re.sub(r'\s+', ' ', title), address))
    return found


LOOSE_SHARE, LOOSE_LEAD, LOOSE_NAMES = 0.5, 0.2, 2   # a headline the site words differently (see match)


def _words(text):
    """Folded words of a headline or an address's last part, without possessives (tech's -> tech)."""
    text = re.sub(r"['’]s\b", '', text or '')
    return set(w for w in re.split(r"[^\w]+", timed_words.fold(text)) if len(w) > 2 and w not in story_footage.STOPWORDS)


def _slug(address):
    from urllib.parse import unquote, urlsplit
    path = [p for p in urlsplit(address or '').path.split('/') if p]
    return unquote(path[-1]) if path else ''


def _names(headline):
    """The words that name things in a headline: capitalised (not the first word), numbers, long words."""
    tokens = re.findall(r"[\w'’]+", re.sub(r"['’]s\b", '', headline or ''))
    return set(timed_words.fold(t) for i, t in enumerate(tokens)
               if re.search(r'\d', t) or (i and t[:1].isupper()) or len(t) >= 7)


def match(headline, listed):
    """The address of the listed item whose title is the headline (nearly all of the headline's words, and no
    other item as close), or None. Google cuts long headlines with "...": the words it shows must be there.
    Google's headline can be the site's sharing title, worded otherwise than its feed ("African tech's
    acquisition wave heads for a cash test" for "The money, exits and rules that will test African tech in 2027",
    at .../africa-tech-acquisition-wave-in-2027/): then the words of the title and of the address together must hold
    half the headline's words, two of its names among them, and lead every other item by a clear margin."""
    cut = re.sub(r'(\.\.\.|…)\s*$', '', headline or '')
    wanted = set(w for w in timed_words.fold(cut).split() if len(w) > 1)
    if len(wanted) < MIN_WORDS:
        return None
    scored = []
    for title, address in listed:
        words = set(timed_words.fold(title).split())
        scored.append((len(wanted & words) / float(len(wanted)), address))
    scored.sort(reverse=True)
    if scored and scored[0][0] >= MIN_SHARE:
        if len(scored) > 1 and scored[1][1] != scored[0][1] and scored[1][0] > scored[0][0] - 0.1:
            return None      # two items fit: not sure which
        return scored[0][1]
    wanted, names = _words(cut), _names(cut) & _words(cut)
    loose = []
    for title, address in listed:
        words = _words(title) | _words(_slug(address).replace('-', ' '))
        loose.append((len(wanted & words) / float(len(wanted)), len(names & words), address))
    loose.sort(reverse=True)
    if not loose or loose[0][0] < LOOSE_SHARE or loose[0][1] < LOOSE_NAMES:
        return None
    if len(loose) > 1 and loose[1][2] != loose[0][2] and loose[1][0] > loose[0][0] - LOOSE_LEAD + 1e-9:
        return None
    return loose[0][2]


def is_outlet(description):
    return bool(MEDIA_WORDS.search(description or ''))
