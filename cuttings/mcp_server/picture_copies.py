"""A larger copy of a picture: found among its page's pictures, checked to be ours, its detail measured,
and offered to download under an id."""
import os
import re
from urllib.parse import urljoin

from cuttings.mcp_server import failures, imaging, privacy, safety, state
from cuttings.research import picture_detail, picture_match, provenance

MAX_TRIED = 8                      # pictures of the page that are fetched to find the copy
MAX_PAGE_BYTES = 3 * 1024 * 1024
PICTURE = re.compile(r'''[^"'\s<>()\\,]+\.(?:jpe?g|png|webp)(?:\?[^"'\s<>()\\,]*)?''', re.I)
META = re.compile(r'''<meta[^>]+(?:og:image|twitter:image)[^>]*?content=["']([^"']+)''', re.I)


def page_pictures(html, address, size=None):
    """Addresses of the pictures a page names, most promising first: its og:image, then addresses that carry
    the wanted size (size: (width, height)), then the rest in page order."""
    html = html.replace('\\/', '/').replace('&amp;', '&')
    found = []
    for src in META.findall(html) + PICTURE.findall(html):
        src = urljoin(address, src.strip())
        if src.startswith('http') and src not in found:
            found.append(src)
    first = set(urljoin(address, m.strip()) for m in META.findall(html))
    marks = [str(n) for n in size or () if n]
    return sorted(found, key=lambda src: (src not in first, not any(m in src for m in marks)))


def verify(card, ours, owner_id=None, project=None):
    """Sets card['detail']: {'verdict': 'more detail' | 'enlarged' | 'not verified', 'times', 'share',
    'picture': its address, 'id' (to download it, when it holds more detail), 'why' (when not verified)}.
    ours: our picture (PIL). The page's pictures are fetched (at most MAX_TRIED) through the guard."""
    card['detail'] = _measured(card, ours, owner_id, project)
    return card


def _measured(card, ours, owner_id, project):
    address = card.get('address')
    if not address:
        return {'verdict': 'not verified', 'why': card.get('address_note') or 'its address was not looked up'}
    if safety.url_problem(address):
        return {'verdict': 'not verified', 'why': 'its page is not a public address'}
    try:
        reply = state.session.images.open_url(address, None, 15, retries=1)
        html = reply.read(MAX_PAGE_BYTES).decode('utf-8', 'replace')
    except Exception as e:
        return {'verdict': 'not verified', 'why': 'its page could not be read: %s' % failures.plain_error(e)[:80]}
    cache = state.session.project_dir('.cache', project)
    for src in page_pictures(html, address, (card.get('width'), card.get('height')))[:MAX_TRIED]:
        if safety.url_problem(src):
            continue
        status, _, temp = state.session.images.fetch_to_file(src, cache, socket_timeout=15, retries=1)
        if status != 'success':
            continue
        keep = False
        try:
            with imaging.open_image(temp) as opened:
                size = opened.size
                if provenance.scale({'width': size[0], 'height': size[1]}, ours.size) < picture_detail.MIN_SIDE_GAIN:
                    continue
                picture = opened.convert('RGB')
            match = picture_match.compare(ours, picture)
            if match['kind'] not in provenance.COPY_KINDS or match.get('covers', 1.0) < provenance.WHOLE:
                continue
            times = provenance.scale({'width': size[0], 'height': size[1], 'match': match}, ours.size)
            found = dict(picture_detail.more_detail(picture, times), picture=src, width=size[0], height=size[1])
            if found['verdict'] == 'more detail':
                keep = True
                found['id'] = offer(card, found, owner_id, temp)
            elif found['verdict'] != 'enlarged':
                found = dict(found, verdict='not verified', why='too close to our size or too flat to tell')
            return found
        except Exception:
            continue
        finally:
            if not keep:
                state.session.images.remove_file(temp)
    return {'verdict': 'not verified', 'why': 'no larger copy of ours among the pictures its page names'}


def offer(card, detail, owner_id=None, cached_file=None):
    """The id under which download() saves the verified larger copy (next to ours: larger_version_of)."""
    record = {'type': 'image', 'query': None, 'url': detail['picture'], 'page': card.get('address'),
              'site': card.get('site'), 'title': card.get('title'), 'width': detail.get('width'),
              'height': detail.get('height'), 'larger_version_of': owner_id, 'cached_file': cached_file,
              'format': os.path.splitext(detail['picture'].split('?')[0])[1].lstrip('.').lower().replace('jpeg', 'jpg') or 'jpg'}
    record['do_not_show'] = privacy.flags(record['title'] or '')
    return state.session.new_id('img', record)


def offered(card, owner_id=None):
    """The download id of a verified larger copy, given again when it is from an earlier session."""
    detail = card.get('detail') or {}
    if detail.get('verdict') != 'more detail' or not detail.get('picture'):
        return None
    if detail.get('id') not in state.session.results:
        detail['id'] = offer(card, detail, owner_id)
    return detail['id']
