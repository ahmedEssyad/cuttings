"""The pictures a page holds, read from its code (no network): img and picture tags (the largest of a srcset),
the page's own picture fields (og:image, JSON-LD), posters of its videos, pictures in its styles and scripts.
Icons, tracking dots and pictures drawn into the page (data:, SVG) are left."""
import json
import re
from urllib.parse import urljoin

from cuttings.capture import embedded_videos

MOST = 300
SMALL = 100                # px: an img the page itself sizes under this is an icon
FILE = r'(?:jpe?g|png|webp|gif|avif)'
FILE_ADDRESS = re.compile(r'\.%s(\?|$)' % FILE, re.I)
QUOTED_FILE = re.compile(r'''["'`]((?:https?:)?[\w./%%~+:@,-]*/[\w.%%~+@,-]+\.%s(?:\?[^"'`\s<>\\]*)?)["'`]''' % FILE, re.I)
TAG = re.compile(r'<(img|source|meta|video)\b([^>]*)>', re.I)
STYLE_PICTURE = re.compile(r'''url\(\s*["']?([^"')\s]+\.%s(?:\?[^"')\s]*)?)["']?\s*\)''' % FILE, re.I)
ICON = re.compile(r'(favicon|sprite|spacer|pixel|blank|1x1|/icons?[/-]|[/_-]icon[._-])', re.I)
PICTURE_FIELDS = ('og:image', 'og:image:url', 'og:image:secure_url', 'twitter:image', 'twitter:image:src')


def is_file(address):
    """The address ends like a picture file."""
    return bool(FILE_ADDRESS.search((address or '').split('#')[0]))


def largest_of(srcset):
    """The address of the largest picture a srcset lists (by its width or density), or ''."""
    best, most = '', -1.0
    for part in re.split(r',\s+|,(?=https?:|/)', srcset or ''):
        words = part.split()
        if not words:
            continue
        found = re.match(r'^([\d.]+)[wx]$', words[-1]) if len(words) > 1 else None
        size = float(found.group(1)) if found else 0.0
        if size > most:
            best, most = words[0], size
    return best


def _number(text):
    found = re.match(r'\s*(\d+)', text or '')
    return int(found.group(1)) if found else None


def in_scripts(text, base):
    """Addresses of picture files written in a script or a style (quoted, or in url(...)), in order."""
    found = []
    for address in QUOTED_FILE.findall(text or '') + STYLE_PICTURE.findall(text or ''):
        address = urljoin(base, address.replace('\\/', '/'))
        if address.startswith(('http://', 'https://')) and address not in found and not ICON.search(address):
            found.append(address)
    return found[:MOST]


def found(html, base):
    """[{'url', 'how', 'title', 'known'}] in the order of the page, each address once (at most MOST). how: 'tag'
    (img, picture, a video's poster), 'page field' (og:image, JSON-LD), 'style', 'script'. known: the page
    says it is a picture (an address need not end like a picture file)."""
    html = html or ''
    pictures, seen = [], set()

    def add(address, how, title=''):
        if not (address or '').strip() or address.startswith(('data:', 'blob:', '#')):
            return
        address = urljoin(base, address.strip())
        if not address.startswith(('http://', 'https://')) or address in seen or ICON.search(address) \
                or re.search(r'\.(svg|ico)(\?|$)', address, re.I):
            return
        seen.add(address)
        pictures.append({'url': address, 'how': how, 'title': title, 'known': True})

    for kind, tag in TAG.findall(html):
        kind, attribute = kind.lower(), embedded_videos.attribute
        if kind == 'img':
            sizes = [n for n in (_number(attribute(tag, 'width')), _number(attribute(tag, 'height'))) if n is not None]
            if sizes and max(sizes) < SMALL:
                continue
            address = largest_of(attribute(tag, 'srcset') or attribute(tag, 'data-srcset')) \
                or attribute(tag, 'data-src') or attribute(tag, 'src')
            add(address, 'tag', attribute(tag, 'alt') or attribute(tag, 'title'))
        elif kind == 'source' and (attribute(tag, 'type').lower().startswith('image/') or (
                attribute(tag, 'srcset') and not attribute(tag, 'src'))):
            add(largest_of(attribute(tag, 'srcset')), 'tag')
        elif kind == 'video':
            add(attribute(tag, 'poster'), 'tag', attribute(tag, 'title') or attribute(tag, 'aria-label'))
        elif kind == 'meta' and (attribute(tag, 'property') or attribute(tag, 'name')).lower() in PICTURE_FIELDS:
            add(attribute(tag, 'content'), 'page field')
    for block in embedded_videos.JSON_LD.findall(html):
        try:
            data = json.loads(block)
        except ValueError:
            continue
        for item in embedded_videos.objects(data):
            for key in ('image', 'thumbnailUrl'):
                value = item.get(key)
                for one in value if isinstance(value, list) else [value]:
                    one = one.get('url') if isinstance(one, dict) else one
                    if isinstance(one, str):
                        add(one, 'page field', item.get('name') if isinstance(item.get('name'), str) else '')
    for address in STYLE_PICTURE.findall(re.sub(r'<script\b.*?</script>', ' ', html, flags=re.I | re.S)):
        add(address, 'style')
    for block in embedded_videos.SCRIPT_BLOCK.findall(html):
        for address in in_scripts(block, base):
            add(address, 'script')
    return pictures[:MOST]


def in_data(value, base):
    """The pictures in a site's data (parsed JSON): every text ending like a picture file, with the title of
    the entry that holds it ('field': its name there; 'entry': shared by the pictures of one entry)."""
    pictures, seen = [], set()
    for entry, item in enumerate(embedded_videos.objects(value)):
        texts = dict((k, v) for k, v in item.items() if isinstance(v, str))
        title = next((texts[k] for k in ('title', 'name', 'headline') if texts.get(k)), '')
        for field, text in texts.items():
            address = urljoin(base, text.strip())
            if is_file(text) and address.startswith(('http://', 'https://')) and address not in seen \
                    and not ICON.search(address):
                seen.add(address)
                pictures.append({'url': address, 'how': 'data', 'title': re.sub(r'\s+', ' ', title).strip(),
                                 'field': field, 'entry': '%s#%d' % (base, entry), 'known': True})
    return pictures[:MOST]
