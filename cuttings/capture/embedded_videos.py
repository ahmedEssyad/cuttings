"""The videos a page holds, read from its code (no network): video and source tags, the page's own video
fields (og:video, JSON-LD), players of video sites in frames, and addresses of video files in its scripts."""
import html as html_text
import json
import re
from urllib.parse import urljoin, urlparse

MOST = 300
FILE = r'(?:mp4|m4v|webm|mov|m3u8|mpd)'
FILE_ADDRESS = re.compile(r'\.%s(\?|#|$)' % FILE, re.I)
QUOTED_FILE = re.compile(r'''["'`]((?:https?:)?[\w./%%~+:-]*/[\w.%%~+-]+\.%s(?:\?[^"'`\s<>\\]*)?)["'`]''' % FILE, re.I)
TAG = re.compile(r'<(video|source|iframe|meta)\b([^>]*)>', re.I)
VIDEO_BLOCK = re.compile(r'<video\b[^>]*>.*?</video\s*>', re.I | re.S)
JSON_LD = re.compile(r'<script\b[^>]*type=["\']application/ld\+json["\'][^>]*>(.*?)</script>', re.I | re.S)
SCRIPT_BLOCK = re.compile(r'<script\b[^>]*>(.*?)</script>', re.I | re.S)
TITLE = re.compile(r'<title\b[^>]*>(.*?)</title>', re.I | re.S)
PLAYERS = re.compile(r'^https?://([\w-]+\.)*(youtube(-nocookie)?\.com/embed/|player\.vimeo\.com/video/|'
                     r'dailymotion\.com/embed/|fast\.wistia\.(net|com)/embed/|loom\.com/embed/|'
                     r'streamable\.com/[eo]/|stream\.mux\.com/|player\.twitch\.tv/|rumble\.com/embed/|'
                     r'facebook\.com/plugins/video|ted\.com/talks/)', re.I)
DATA_PATH = re.compile(r'''["'`](/?(?:api/[\w/.~-]+|[\w/.~-]+\.json)(?:\?[\w=&.%~-]*)?)["'`]''')
LINK = re.compile(r'<a\b[^>]*>', re.I)
PICTURE = re.compile(r'\.(jpe?g|png|webp|avif)(\?|$)', re.I)
NOT_A_PAGE = re.compile(r'\.(?!html?$|php$|aspx?$)[a-z0-9]{2,5}$', re.I)
VIDEO_FIELDS = ('og:video', 'og:video:url', 'og:video:secure_url', 'twitter:player:stream')


def is_file(address):
    """The address is a video file (or a stream's list), not a page."""
    return bool(FILE_ADDRESS.search((address or '').split('#')[0]))


def attribute(tag, name):
    found = re.search(r'''(?<![\w-])%s\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s>]+))''' % re.escape(name), tag, re.I)
    return html_text.unescape(next((g for g in found.groups() if g is not None), '')).strip() if found else ''


def objects(value):
    if isinstance(value, dict):
        yield value
        for inner in value.values():
            yield from objects(inner)
    elif isinstance(value, list):
        for inner in value:
            yield from objects(inner)


def page_title(html):
    found = TITLE.search(html or '')
    return re.sub(r'\s+', ' ', html_text.unescape(found.group(1))).strip() if found else ''


def in_scripts(text, base):
    """Addresses of video files written in a script (quoted, ending like a video file), in order."""
    found = []
    for address in QUOTED_FILE.findall(text or ''):
        address = urljoin(base, address.replace('\\/', '/'))
        if address.startswith(('http://', 'https://')) and address not in found:
            found.append(address)
    return found[:MOST]


def found(html, base):
    """[{'url', 'how', 'poster', 'title'}] in the order of the page, each address once (at most MOST). how: 'tag'
    (a video or source tag), 'page field' (og:video, JSON-LD), 'player' (a video site's player in a frame),
    'script' (a video file named in the page's code)."""
    html = html or ''
    videos, seen = [], set()

    def add(address, how, poster='', title=''):
        address = urljoin(base, (address or '').strip())
        if not address.startswith(('http://', 'https://')) or address in seen:
            return
        seen.add(address)
        videos.append({'url': address, 'how': how, 'poster': urljoin(base, poster) if poster else '', 'title': title})

    for block in VIDEO_BLOCK.findall(html) + [m.group(0) for m in re.finditer(r'<video\b[^>]*>', html, re.I)]:
        opening = re.match(r'<video\b[^>]*>', block, re.I).group(0)
        poster = attribute(opening, 'poster')
        title = attribute(opening, 'title') or attribute(opening, 'aria-label')
        for kind, tag in [('video', opening)] + [(k.lower(), t) for k, t in TAG.findall(block) if k.lower() == 'source']:
            address = attribute(tag, 'src') or attribute(tag, 'data-src')
            if address and not address.startswith(('blob:', 'data:')):
                add(address, 'tag', poster, title)
    for kind, tag in TAG.findall(html):
        kind = kind.lower()
        if kind == 'meta' and (attribute(tag, 'property') or attribute(tag, 'name')).lower() in VIDEO_FIELDS:
            address = urljoin(base, attribute(tag, 'content'))
            if is_file(address) or PLAYERS.match(address):
                add(address, 'page field')
        elif kind == 'iframe':
            address = urljoin(base, attribute(tag, 'src') or attribute(tag, 'data-src'))
            if PLAYERS.match(address):
                add(address, 'player', title=attribute(tag, 'title'))
    for block in JSON_LD.findall(html):
        try:
            data = json.loads(block)
        except ValueError:
            continue
        for item in objects(data):
            kinds = item.get('@type')
            if 'VideoObject' in (kinds if isinstance(kinds, list) else [kinds]):
                poster = item.get('thumbnailUrl')
                poster = poster[0] if isinstance(poster, list) and poster else poster
                for key in ('contentUrl', 'embedUrl'):
                    address = item.get(key)
                    if isinstance(address, str) and (key == 'contentUrl' or PLAYERS.match(urljoin(base, address))):
                        add(address, 'page field', poster if isinstance(poster, str) else '',
                            item.get('name') if isinstance(item.get('name'), str) else '')
                        break
    for block in SCRIPT_BLOCK.findall(html):     # in scripts only: an attribute is read from its tag
        for address in in_scripts(block, base):
            add(address, 'script')
    return videos[:MOST]


def data_addresses(text, base):
    """Addresses of the site's own data a script names (a path under api/, or a .json file), in order."""
    host, found = urlparse(base).netloc, []
    for path in DATA_PATH.findall(text or ''):
        address = urljoin(base, path)
        if urlparse(address).netloc == host and address not in found:
            found.append(address)
    return found


def in_data(value, base):
    """The videos in a site's data (parsed JSON): every text ending like a video file, with the title and the
    picture of the entry that holds it ('field': the name it has there, e.g. preview_url; 'entry': a number
    shared by the videos of one entry - versions of one video)."""
    videos, seen = [], set()
    for entry, item in enumerate(objects(value)):
        texts = dict((k, v) for k, v in item.items() if isinstance(v, str))
        title = next((texts[k] for k in ('title', 'name', 'headline') if texts.get(k)), '')
        poster = next((v for v in texts.values() if PICTURE.search(v)), '')
        for field, text in texts.items():
            address = urljoin(base, text.strip())
            if is_file(text) and address.startswith(('http://', 'https://')) and address not in seen:
                seen.add(address)
                videos.append({'url': address, 'how': 'data', 'poster': urljoin(base, poster) if poster else '',
                               'title': re.sub(r'\s+', ' ', title).strip(), 'field': field,
                               'entry': '%s#%d' % (base, entry)})
    return videos[:MOST]


def site_pages(html, base):
    """The pages of the same site the page links to: each path once (not the page itself, no files)."""
    host, here, found = urlparse(base).netloc, urlparse(base).path.rstrip('/'), []
    for tag in LINK.findall(html or ''):
        parts = urlparse(urljoin(base, attribute(tag, 'href')))
        path = parts.path.rstrip('/')
        if parts.scheme in ('http', 'https') and parts.netloc == host and path != here \
                and not NOT_A_PAGE.search(path) and path not in found:
            found.append(path)
    return ['%s://%s%s' % (urlparse(base).scheme, host, path) for path in found]
