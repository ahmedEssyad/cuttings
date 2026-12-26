"""The documents a page holds, read from its code (no network): links to PDF, Markdown, text and office files,
PDFs shown in a frame or an embed, and document files named in its scripts and data."""
import html as html_text
import re
from urllib.parse import urljoin

from cuttings.capture import embedded_videos

MOST = 300
ENDINGS = ('pdf', 'md', 'markdown', 'txt', 'rst', 'rtf', 'csv', 'docx', 'doc', 'pptx', 'ppt', 'xlsx', 'xls', 'odt', 'epub')
FILE = r'(?:%s)' % '|'.join(ENDINGS)
FILE_ADDRESS = re.compile(r'\.(%s)(\?|$)' % '|'.join(ENDINGS), re.I)
QUOTED_FILE = re.compile(r'''["'`]((?:https?:)?[\w./%%~+:@,-]*/[\w.%%~+@, -]+\.%s(?:\?[^"'`\s<>\\]*)?)["'`]''' % FILE, re.I)
ANCHOR = re.compile(r'<a\b([^>]*)>(.*?)</a\s*>', re.I | re.S)
SHOWN = re.compile(r'<(iframe|embed|object)\b([^>]*)>', re.I)
NOT_FOR_READERS = re.compile(r'/(robots|ads|humans|security)\.txt$', re.I)


def ending(address):
    """The kind of document an address ends like ('pdf', 'md', ...), or ''."""
    found = FILE_ADDRESS.search((address or '').split('#')[0])
    return found.group(1).lower() if found else ''


def is_file(address):
    return bool(ending(address))


def _words(code):
    return re.sub(r'\s+', ' ', html_text.unescape(re.sub(r'<[^>]+>', ' ', code or ''))).strip()


def in_scripts(text, base):
    """Addresses of document files written in a script (quoted, with a path), in order."""
    found = []
    for address in QUOTED_FILE.findall(text or ''):
        address = urljoin(base, address.replace('\\/', '/'))
        if address.startswith(('http://', 'https://')) and address not in found and not NOT_FOR_READERS.search(address):
            found.append(address)
    return found[:MOST]


def found(html, base):
    """[{'url', 'how', 'title'}] in the order of the page, each address once (at most MOST). how: 'link' (its
    title: the link's words), 'shown' (a PDF in a frame or an embed), 'script'."""
    html = html or ''
    documents, seen = [], set()

    def add(address, how, title=''):
        if not (address or '').strip():
            return
        address = urljoin(base, address.strip()).split('#')[0]
        if not address.startswith(('http://', 'https://')) or address in seen or not is_file(address) \
                or NOT_FOR_READERS.search(address):
            return
        seen.add(address)
        documents.append({'url': address, 'how': how, 'title': title[:150]})

    attribute = embedded_videos.attribute
    for tag, inside in ANCHOR.findall(html):
        add(attribute(tag, 'href'), 'link', _words(inside) or attribute(tag, 'title') or attribute(tag, 'download'))
    for kind, tag in SHOWN.findall(html):
        add(attribute(tag, 'data' if kind.lower() == 'object' else 'src'), 'shown', attribute(tag, 'title'))
    for block in embedded_videos.SCRIPT_BLOCK.findall(html):
        for address in in_scripts(block, base):
            add(address, 'script')
    return documents[:MOST]


def in_data(value, base):
    """The documents in a site's data (parsed JSON): every text ending like a document file, with the title
    of the entry that holds it ('field': its name there)."""
    documents, seen = [], set()
    for item in embedded_videos.objects(value):
        texts = dict((k, v) for k, v in item.items() if isinstance(v, str))
        title = next((texts[k] for k in ('title', 'name', 'headline') if texts.get(k)), '')
        for field, text in texts.items():
            address = urljoin(base, text.strip())
            if len(text) < 2000 and '\n' not in text.strip() and is_file(text.strip()) \
                    and address.startswith(('http://', 'https://')) and address not in seen:
                seen.add(address)
                documents.append({'url': address, 'how': 'data', 'title': re.sub(r'\s+', ' ', title).strip(),
                                  'field': field})
    return documents[:MOST]
