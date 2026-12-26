"""Every photo of a Facebook post or album, read through Facebook's own photo viewer in its signed-in
browser (accounts_browsers): the post's or album's page is opened once, the viewer at its first photo, and
the viewer's "next" / "previous" walked to both ends - each step inside the page, paced and counted in
Facebook's steps budget. Each photo becomes a picture result at the size the viewer shows (Facebook's
largest), so download saves them the usual way, in the set's order. Only what the pages show is read."""

import time
from urllib.parse import urlparse

from mcp.server.mcpserver.exceptions import ToolError

from cuttings.mcp_server import accounts_browsers, config, formatting, privacy, result_store, state
from cuttings.search import facebook_photos

MOST = 500              # photos of one set
LOAD_WAIT = 15          # seconds for a page's photo links (or the viewer's photo) to show
STEP_WAIT = 8           # seconds for the viewer to show the next photo after a step
FULL_WAIT = 4           # seconds for the full picture to replace the viewer's preview


def _poll(driver, script, ready, wait, *args):
    end, found = time.time() + wait, None
    while True:
        found = driver.execute_script(script, *args)
        if ready(found) or time.time() >= end:
            return found
        time.sleep(0.4)


def _shown(driver, before=None):
    """The viewer's photo once it is another than `before` (the address changes before the picture), at its
    full size when it comes within FULL_WAIT."""
    patience = time.time() + FULL_WAIT
    def ready(view):
        if not view or not (view['src'] or view['video']):
            return False
        full = facebook_photos.full_size(view['src'])
        if full and view['width'] < full[0] * 0.9 and time.time() < patience:
            return False                            # the preview, before the full picture replaces it
        if before is None:
            return bool(view.get('author')) or time.time() >= patience     # its side panel (name, date, caption)
        moved = facebook_photos.fbid_of(view['page']) != facebook_photos.fbid_of(before['page'])
        return moved and (view['src'] != before['src'] or view['video'])
    return _poll(driver, facebook_photos.VIEW_JS, ready, STEP_WAIT if before else LOAD_WAIT)


def _walk(driver, first, wanted_set, forward, seen):
    """(views from `first` (excluded) to the set's end in one direction, True when the viewer came round to a
    photo already seen: a post's viewer goes round in a loop, an album's stops at each end). seen: the photo
    ids met so far, shared by both directions."""
    views, last = [], first
    while len(views) < MOST:
        driver.stepped()
        if not driver.execute_script(facebook_photos.STEP_JS, forward):
            break
        view = _shown(driver, last)
        fbid = facebook_photos.fbid_of(view['page'])
        if fbid == facebook_photos.fbid_of(last['page']):
            return views, False                     # the end of the set: the photo stays
        if fbid in seen:
            return views, True                      # round again: every photo is in
        if wanted_set and facebook_photos.set_of(view['page']) not in ('', wanted_set):
            break                                   # the viewer left the set
        seen.add(fbid)
        views.append(view)
        last = view
    return views, False


def _open_viewer(driver, start):
    """Click the page's link to the photo (inside the page: a step); open it as a page if that does nothing."""
    driver.stepped()
    clicked = driver.execute_script(
        "var want = arguments[0], a = Array.from(document.querySelectorAll('a[href]')).find(function(a){ return a.href === want; });"
        "if (!a) return false; a.click(); return true;", start)
    if clicked:
        view = _poll(driver, facebook_photos.VIEW_JS, lambda v: v and facebook_photos.fbid_of(v['page'])
                     == facebook_photos.fbid_of(start) and (v['src'] or v['video']), LOAD_WAIT)
        if facebook_photos.fbid_of(view['page']) == facebook_photos.fbid_of(start):
            return _shown(driver)                   # its full picture, not the preview first shown
    driver.get(start)
    return _shown(driver)


def read(address):
    """{'title', 'views': [viewer states in the set's order], 'shown_more': '+N' of the post, 'kind',
    'note'} for a Facebook post, album or photo address."""
    kind = facebook_photos.kind(address)

    def reader(driver):
        if kind == 'photo':
            view = _shown(driver)
            return {'title': view['title'], 'views': [view] if view['src'] or view['video'] else [], 'shown_more': 0}
        found = _poll(driver, facebook_photos.LINKS_JS, lambda f: f and f['links'], LOAD_WAIT)
        wanted = facebook_photos.set_of(address) if kind == 'album' else ''
        start = facebook_photos.start_of(found['links'], wanted)
        result = {'title': found['title'], 'text': found.get('text') or '', 'views': [],
                  'shown_more': facebook_photos.more_than_shown(found['links'])}
        if not start:
            return result
        wanted = wanted or facebook_photos.set_of(start)
        if result['shown_more'] and wanted.startswith('pcb.'):     # the tiles, the last one's "+N" included
            tiles = set(link['href'] for link in found['links'] if facebook_photos.set_of(link['href']) == wanted)
            result['expected'] = len(tiles) - 1 + result['shown_more']   # the "+3" tile is a photo of the 3 (measured)
        if kind == 'post' and not wanted.startswith('pcb.'):
            # a post with one photo (its set is an album): that photo only, not the album around it
            result['views'] = [_open_viewer(driver, start)]
            return result
        first = _open_viewer(driver, start)
        seen = {facebook_photos.fbid_of(first['page'])}
        after, looped = _walk(driver, first, wanted, True, seen)
        before = []
        if not looped and len(after) < MOST:
            driver.get(first['page'])                # back at the first photo, then towards the set's start
            again = _shown(driver)
            if facebook_photos.fbid_of(again['page']) == facebook_photos.fbid_of(first['page']):
                before = _walk(driver, again, wanted, False, seen)[0]
        result['views'] = list(reversed(before)) + [first] + after
        return result
    return accounts_browsers.read_page('facebook', address, reader, tool='download')


def records(address):
    """(records, note) for a Facebook post / album / photo address: a picture result per photo (a video
    result per video in it); ([], note) when it holds none (a video post is then read the usual way)."""
    if not facebook_photos.kind(address):
        return [], ''
    found = read(address)
    shared = facebook_photos.clean_title(found.get('text') or found.get('title') or '')
    made = []
    authors = [view.get('author') for view in found['views'] if view.get('author')]
    for number, view in enumerate(found['views'], 1):
        view['author'] = view.get('author') or _most(authors)
        if facebook_photos.kind(address) == 'post':     # a post's photos share its date (a panel still loading)
            view['when'] = view.get('when') or _most([v.get('when') for v in found['views'] if v.get('when')])
        caption = (found.get('text') if facebook_photos.kind(address) == 'post' else '') or view.get('caption') or ''
        title = formatting.short(' '.join(caption.split()), config.MAX_TITLE_CHARS) or \
            (shared if shared != 'Facebook' else '') or view.get('author') or 'Facebook photo'
        if view['video']:
            record = {'type': 'video', 'url': view['page'], 'page': view['page'], 'site': 'facebook.com',
                      'title': title}
            state.session.new_id('vid', record)
        else:
            size = facebook_photos.full_size(view['src']) or (view['width'], view['height'])
            path = urlparse(view['src']).path.lower()
            record = {'type': 'image', 'url': view['src'], 'page': view['page'], 'site': 'facebook.com',
                      'title': title, 'width': size[0], 'height': size[1],
                      'format': 'png' if path.endswith('.png') and 'dst-jpg' not in view['src'] else 'jpg',
                      'license_hint': 'unknown - check before use', 'picture': view['src'],
                      'details': 'photo %d of %d' % (number, len(found['views']))}
            state.session.new_id('img', record)
        record.update(found_on=address, found_how='facebook viewer', query=None, given_by='address',
                      author=view.get('author') or None, published=view.get('when') or None,
                      text=caption[:4000] or None)
        record['do_not_show'] = privacy.record_flags(record)
        made.append(record)
    result_store.keep(made)
    if not made:
        return [], ''
    pictures = sum(1 for r in made if r['type'] == 'image')
    videos = len(made) - pictures
    what = ', '.join(p for p in ('%d photo%s' % (pictures, '' if pictures == 1 else 's') if pictures else '',
                                 '%d video%s' % (videos, '' if videos == 1 else 's') if videos else '') if p)
    note = '%s: %s found in Facebook\'s viewer (%s): %s%s' % (
        address, what, facebook_photos.kind(address), ', '.join(r['id'] for r in made[:8]),
        ' ...' if len(made) > 8 else '')
    if found.get('expected') and len(made) < found['expected']:
        note += '. The post says it holds %d: %d were reached in the viewer' % (found['expected'], len(made))
    if facebook_photos.kind(address) == 'photo':
        note += '. One photo: the post\'s or album\'s address gives all of them'
    return made, note


def _most(values):
    return max(set(values), key=values.count) if values else ''


def not_read(address, error):
    """The line for a Facebook address that could not be read (not signed in, paused, a check)."""
    message = error.args[0] if isinstance(error, ToolError) and error.args else str(error)
    return '%s: not saved - %s' % (address, message)
