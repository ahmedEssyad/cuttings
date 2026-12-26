"""The videos, the pictures or the documents of a page given by its address: when no video site answers for the address, the
page is read (plain requests through the guard) and each one it holds becomes a result with an id. A site's
home address stands for the site: the pages it links to are read too."""
import json
import re
from urllib.parse import urljoin, urlparse

from cuttings.capture import blocking, embedded_documents, embedded_pictures, embedded_videos
from cuttings.mcp_server import result_store, safety, state

MAX_PAGE, MAX_SCRIPT, MAX_SCRIPTS, MAX_DATA, MAX_PAGES, WORKERS = 2 * 1024 * 1024, 1500 * 1024, 4, 6, 15, 4
SCRIPT = re.compile(r'<script\b[^>]*\bsrc=["\']([^"\']+)["\']', re.I)


def has_extractor(address):
    """A video site yt-dlp knows answers for this address (its own page reader, not the general one)."""
    try:
        from yt_dlp import extractor      # an optional extra
    except ImportError:
        return False
    return any(reader.suitable(address) for reader in extractor.gen_extractor_classes()
               if reader.IE_NAME != 'generic')


def is_page(address):
    """An address to read for the videos it holds: not a video file, not a page of a known video site."""
    plain = address.split('#')[0]
    return not embedded_videos.is_file(address) and not result_store.PICTURE_ADDRESS.search(plain) \
        and not result_store.DOCUMENT_ADDRESS.search(plain) and not has_extractor(address)


def _get(address, limit, timeout=12):
    if safety.url_problem(address):
        return ''
    try:
        return state.session.images.open_url(address, None, timeout, retries=1).read(limit).decode('utf-8', 'replace')
    except Exception:
        return ''


def _in_browser(address):
    """The page's code as the session's Chrome has it once loaded ('' when it is refused or shows a check)."""
    from cuttings.mcp_server import browsing      # (browsing imports the session's services)
    try:
        with state.session.browser_lock():
            browsing.open_page(address)
            if blocking.page_blocked_reason(state.session.browser):
                return ''
            return state.session.browser.page_source or ''
    except Exception:
        return ''


READERS = {'videos': embedded_videos, 'pictures': embedded_pictures, 'documents': embedded_documents}
KINDS = {'videos': 'video', 'pictures': 'image', 'documents': 'document'}     # what download(page=...) may ask for


def _from_data(address, reader):
    try:
        return reader.in_data(json.loads(_get(address, MAX_PAGE, 8) or 'null'), address)
    except ValueError:
        return []


def _size(address):
    """The file's size as the site states it (the answer's headers; the file is not read), or None."""
    if safety.url_problem(address):
        return None
    try:
        reply = state.session.images.open_url(address, None, 8, retries=0)
        try:
            return int(reply.headers.get('Content-Length') or 0) or None
        finally:
            reply.close()
    except Exception:
        return None


def main_versions(videos):
    """(kept, left out): an entry of the site's data that holds several videos or pictures (a film and its short
    loop, one video in two formats, a picture and its small copy) counts once - its largest file. Without sizes
    every version stays."""
    groups = {}
    for video in videos:
        if video.get('entry'):
            groups.setdefault(video['entry'], []).append(video)
    several = [v for group in groups.values() if len(group) > 1 for v in group]
    if not several:
        return videos, []
    with state.ProjectPool(max_workers=8, thread_name_prefix='cuttings-sizes') as pool:
        sizes = dict(zip((v['url'] for v in several), pool.map(_size, (v['url'] for v in several))))
    left = []
    for group in groups.values():
        if len(group) > 1 and all(sizes.get(v['url']) for v in group):
            largest = max(group, key=lambda v: sizes[v['url']])
            left += [v for v in group if v is not largest]
    return [v for v in videos if not any(v is other for other in left)], left


def find(address, reader=embedded_videos, browser=False):
    """(found, page title, the page's code): reader.found on the page, then what is in the site's own data
    its scripts name (api/..., *.json; the first MAX_DATA); when all that names none, the files and data named
    in the scripts of the same site it loads (the first MAX_SCRIPTS). reader: embedded_videos or
    embedded_pictures. browser: when a plain request gets nothing (a site that refuses it: Cloudflare's 520), the
    page as the session's Chrome shows it."""
    html = _get(address, MAX_PAGE) or (_in_browser(address) if browser else '')
    if not html:
        return [], '', ''
    media = reader.found(html, address)

    def add(more):
        media.extend(m for m in more if m['url'] not in [known['url'] for known in media])
    inline = '\n'.join(embedded_videos.SCRIPT_BLOCK.findall(html))
    for data in embedded_videos.data_addresses(inline, address)[:MAX_DATA]:
        add(_from_data(data, reader))
    if not media:
        host = urlparse(address).netloc
        own = [a for a in (urljoin(address, src.replace('&amp;', '&')) for src in SCRIPT.findall(html))
               if urlparse(a).netloc == host]
        for script in own[:MAX_SCRIPTS]:
            text = _get(script, MAX_SCRIPT, 8)
            add({'url': found, 'how': 'script', 'poster': '', 'title': ''} for found in reader.in_scripts(text, address))
            for data in embedded_videos.data_addresses(text, address)[:MAX_DATA]:
                add(_from_data(data, reader))
    return media[:reader.MOST], embedded_videos.page_title(html), html


def _of_site(address, reader):
    """[(page, found, title)]: the page, and for a site's home address the pages it links to (MAX_PAGES)."""
    media, title, html = find(address, reader, browser=True)
    pages = [(address, media, title)]
    if urlparse(address).path.strip('/') == '' and html:
        others = embedded_videos.site_pages(html, address)[:MAX_PAGES]
        with state.ProjectPool(max_workers=WORKERS, thread_name_prefix='cuttings-pages') as pool:
            for page, (found, name, _) in zip(others, pool.map(lambda other: find(other, reader), others)):
                pages.append((page, found, name))
    return pages


def records(address, wanted='videos'):
    """(records, note) for a page's address: one result per video (or picture, wanted='pictures') found, with
    found_on = its page; no records when it is not a page to read or holds none (note says so)."""
    if not is_page(address):
        return [], ''
    reader, kind = READERS[wanted], KINDS[wanted]
    one = wanted[:-1]
    made, counts, left = [], [], []
    for page, media, title in _of_site(address, reader):
        new = 0
        media = [m for m in media if m['url'] not in [r['url'] for r in made] + [m['url'] for m in left]]
        media, others = main_versions(media)
        left += others
        for item in media[:reader.MOST - len(made)]:
            record = result_store.restore(item['url'])
            if record is None:
                record, _ = result_store.from_address(item['url'], None if kind == 'video' else kind)
            if record is None or record.get('type') != kind or record in made:
                continue
            record.update(found_on=page, found_how=item['how'], found_field=item.get('field'))
            if item['title'] and not record.get('title'):
                record['title'] = item['title']
            if item.get('poster') and not record.get('thumbnail_url'):
                record['thumbnail_url'] = item['poster']
            if kind != 'video' and not record.get('page'):
                record['page'] = page
            record.setdefault('page_title', title)
            made.append(record)
            new += 1
        if new:
            counts.append('%d on %s' % (new, urlparse(page).path or '/'))
    result_store.keep(made)
    if not made:
        return [], '%s: no %s found in the page\'s code or the data it names (%s)' % (
            address, one, 'a player that loads later is not seen); tried as a video\'s page' if kind == 'video'
            else 'what a script draws later is not seen')
    fields = sorted(set(m.get('field') or 'another version' for m in left))
    return made, '%s: %d %s%s found (%s): %s%s' % (
        address, len(made), one, '' if len(made) == 1 else 's', ', '.join(counts),
        ', '.join(r['id'] for r in made[:8]) + (' ...' if len(made) > 8 else ''),
        '. Left out: %d smaller version%s of the same %s (%s); download one by its address' % (
            len(left), '' if len(left) == 1 else 's', wanted, ', '.join(fields)) if left else '')
