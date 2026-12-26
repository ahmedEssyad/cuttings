"""Searching by picture: Google Lens through the Google lane, every result's thumbnail checked against
our picture, addresses looked up only for the copies reported, a cache per picture."""
import io
import json
import os
import time
from concurrent.futures import ThreadPoolExecutor

from mcp.server.mcpserver.exceptions import ToolError

from cuttings.mcp_server import imaging, links, picture_copies, picture_uploads, safety, state
from cuttings.research import asset_evidence, picture_match, provenance, wayback
from cuttings.search.pictures import lens

MAX_CHECKED = 30          # results whose thumbnail is checked (Google ranks the closest first)
THUMBNAIL_WORKERS = 8
MAX_LOOK_UPS = 5          # real addresses looked up per search (one Google lookup each)
CACHE_FOLDER = '.picture_search'
CACHE_DAYS = 30
CACHE_VERSION = 2         # raised when copies are judged differently: older searches are not reused
NOT_READ = ('Google Lens did not show its "Exact matches" results for this picture: it may not have been able '
            'to fetch the picture from its address, or its page has changed. Nothing is concluded from it.')


def search(entry, story_date=None, look_ups=3, archive=True, refresh=False, entities=(), upload=False):
    """Searches the picture of a manifest entry (by its source_url; upload=True: by sending Google a copy of
    the file, only after the user agreed) and reports on its copies:
    {'found': provenance.summary, 'reported': the copies named in the reply, each once, 'cached_days': the
    age of a reused search or None, 'archive': None, or ({'date', 'snapshot'} or None, why) for the earliest
    copy's page, 'picture_archive': the same for the picture's own address}."""
    key = cache_key(entry, upload)
    saved = None if refresh else cached(key)
    if saved:
        cards, size = saved['cards'], tuple(saved['size'])
    elif upload:
        with picture_uploads.prepared(entry['file']) as copy:
            cards, size = check(entry['file'], lens_cards(copy, upload=True))
    else:
        cards, size = check(entry['file'], lens_cards(entry['source_url']))
    source = entry.get('page') if any(asset_evidence.on_domain(entry.get('page'), e.get('domains'))
                                      for e in entities or []) else entry.get('source_url')
    summarize = lambda: provenance.summary(cards, size, story_date, entities, source)  # noqa: E731
    found, changed, left = summarize(), False, max(0, min(look_ups, MAX_LOOK_UPS))
    for _ in range(2):       # again: an address can change whose site a copy is on, and so the verdict
        for card in named(found):
            if left and not card.get('address') and not card.get('address_note'):
                left -= 1
                changed |= bool(look_up(card).get('address'))
        found = summarize()
    waiting = [c for c in found['unverified'] if c.get('address') and not c.get('detail')]
    if waiting and not found['larger']:
        with imaging.open_image(entry['file']) as opened:
            ours = opened.convert('RGB')
        for card in waiting:
            picture_copies.verify(card, ours, entry.get('id'))
            changed = True
            if card['detail']['verdict'] == 'more detail':
                break
        found = summarize()
    if found['larger']:
        picture_copies.offered(found['larger'], entry.get('id'))
    earliest = found['earliest']
    first = own = None
    if archive:
        page = earliest and earliest.get('address')
        known = (earliest or {}).get('archived'), (saved or {}).get('picture_archived')
        with ThreadPoolExecutor(2) as pool:
            asked = [pool.submit(archived, address) if address and not have else None
                     for address, have in ((page, known[0]), (entry.get('source_url'), known[1]))]
        first = (known[0], None) if known[0] else asked[0] and asked[0].result()
        own = (known[1], None) if known[1] else asked[1] and asked[1].result()
        if asked[0] and first[0]:
            earliest['archived'] = first[0]
        changed |= bool((asked[0] and first[0]) or (asked[1] and own[0]))
    if not saved or changed:       # saved again only with something new: the cache still ages
        remember(key, cards, size, picture_archived=(own and own[0]) or (saved or {}).get('picture_archived'),
                 at=(saved or {}).get('time'))
    return {'found': found, 'reported': named(found) + found['enlarged'],
            'cached_days': int((time.time() - saved['time']) // 86400) if saved else None,
            'archive': first if page_wanted(archive, earliest) else None, 'picture_archive': own}


def cache_key(entry, upload=False):
    """A search by the file and one by the address are kept apart: Google answers them differently."""
    return (entry.get('sha256') or entry['id']) + ('.upload' if upload else '')


def page_wanted(archive, earliest):
    return bool(archive and earliest and earliest.get('address'))


def named(found):
    """The copies the reply names, each once: the earliest, the origin, a larger one."""
    cards = [found['earliest'], (found['origin'] or {}).get('card'), found['larger']] + found['unverified'][:1]
    return [c for i, c in enumerate(cards) if c and not any(c is d for d in cards[:i])]


def lens_cards(picture, tool='search_by_picture', upload=False):
    """The exact-match cards Lens gives for the picture at the address picture (two Google pages, in the
    lane), or with upload=True for the picture file at the path picture (three pages)."""
    def read(driver):
        if upload:
            why = lens.upload(driver, picture, before_sending=getattr(driver, 'other_google_page', None))
            if why:
                raise ToolError('Not searched: %s. Nothing is concluded from it.' % why)
            state.session.images.settle(driver)
        first = lens.read_page(driver)
        tab = lens.exact_tab(first)
        if not tab:
            return None
        driver.get(tab)
        state.session.images.settle(driver)
        return lens.read_page(driver)
    page = state.session.google_page(lens.UPLOAD_PAGE if upload else lens.by_address(picture), read, tool=tool)
    if not page or not page.get('results'):
        raise ToolError(NOT_READ)
    return [lens.parse_card(card) for card in page['cards']]


def thumbnail(src):
    """The PIL picture of a card's thumbnail (inline, or fetched from Google's thumbnail server), or None."""
    if not src:
        return None
    if src.startswith('data:'):
        return lens.thumbnail_picture(src)
    if safety.url_problem(src):
        return None
    try:
        from PIL import Image
        data = state.session.images.open_url(src, None, 10, retries=1).read(2 * 1024 * 1024)
        picture = Image.open(io.BytesIO(data))
        picture.load()
        return picture
    except Exception:
        return None


def check(path, cards):
    """cards (the first MAX_CHECKED) with 'match': how each thumbnail relates to the picture at path."""
    with imaging.open_image(path) as opened:
        ours = opened.convert('RGB')
    cards = cards[:MAX_CHECKED]
    with ThreadPoolExecutor(THUMBNAIL_WORKERS) as pool:
        pictures = list(pool.map(thumbnail, [c.get('thumbnail') for c in cards]))
    for card, picture in zip(cards, pictures):
        card['match'] = picture_match.compare(ours, picture) if picture is not None else {'kind': 'not checked'}
        card.pop('thumbnail', None)
    return cards, ours.size


def look_up(card, tool='search_by_picture'):
    """Fills card['address'] (the page behind Google's link), or card['address_note'] saying why not."""
    if card.get('address') or not card.get('link'):
        return card
    address, why = links.google_link(card['link'], tool=tool)
    if why:
        card['address_note'] = why
    else:
        card['address'] = address
    return card


def archived(address):
    """({'date', 'snapshot'} of the first Wayback Machine copy of address, None), (None, None) when it has
    none, or (None, why) when the Wayback Machine could not be asked."""
    try:
        reply = state.session.images.open_url(wayback.earliest_query(address), None, 20, retries=1)
        rows = json.loads(reply.read(1024 * 1024).decode('utf-8', 'replace') or '[]')
    except Exception as e:
        return None, 'the Wayback Machine could not be reached (%s)' % (str(e)[:80] or type(e).__name__)
    return wayback.parse_earliest(rows), None


def _cache_path(digest, project=None):
    return os.path.join(state.session.project_dir(CACHE_FOLDER, project=project), digest + '.json')


def cached(digest, project=None):
    try:
        with open(_cache_path(digest, project), encoding='utf-8') as f:
            saved = json.load(f)
    except (OSError, ValueError):
        return None
    if not isinstance(saved, dict) or saved.get('version') != CACHE_VERSION or \
            time.time() - saved.get('time', 0) >= CACHE_DAYS * 86400:
        return None
    for card in saved.get('cards') or []:
        card.pop('address_note', None)       # a lookup that failed then is tried again
    return saved


def remember(digest, cards, size, project=None, picture_archived=None, at=None):
    """at: the time of the search when only its details were added (the cache ages from the search)."""
    with open(_cache_path(digest, project), 'w', encoding='utf-8') as f:
        json.dump({'version': CACHE_VERSION, 'time': at or time.time(), 'cards': cards, 'size': list(size),
                   'picture_archived': picture_archived}, f, ensure_ascii=False)
