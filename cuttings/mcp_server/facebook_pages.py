"""A Facebook page's albums (account_posts(site='facebook')): read from the page's albums tab in Facebook's
signed-in browser. Measured 14 Dec 2026, hidden: the page's timeline loads almost no posts there (1 after
scrolling: it draws posts as they come into view, and a hidden window draws nothing), but /<page>/photos_albums
lists every album with its name and number of photos. Each album is a result (post-N) whose download saves
every photo at full size (facebook_albums), which is what a page's past event usually is."""

import re
import time
from urllib.parse import urlparse

from mcp.server.mcpserver.exceptions import ToolError

from cuttings.mcp_server import accounts_browsers, privacy, result_cards, social_reading, state
from cuttings.media import timed_words
from cuttings.search import facebook_photos, facebook_posts

ALBUMS_JS = r"""
var seen = {}, out = [];
document.querySelectorAll('a[href*="/media/set/"]').forEach(function(a){
  var m = a.href.match(/set=(a\.\d+)/);
  if (!m || seen[m[1]]) return;
  seen[m[1]] = 1;
  var img = a.querySelector('img');
  out.push({set: m[1], text: (a.innerText || '').trim(), cover: img ? (img.currentSrc || img.src) : ''});
});
return {albums: out, title: document.title};
"""
SETTLE = 2


def read(handle, limit):
    """{'albums': [...], 'title'} from the page's albums tab, scrolled until limit albums or nothing new."""
    def reader(driver):
        found, title, quiet = {}, '', 0
        end = time.time() + 15
        while time.time() < end:
            got = driver.execute_script(ALBUMS_JS)
            if got['albums']:
                break
            time.sleep(0.5)
        for _ in range(min(20, limit // 8 + 2)):
            got = driver.execute_script(ALBUMS_JS)
            title = got['title']
            before = len(found)
            for album in got['albums']:
                found.setdefault(album['set'], album)
            if len(found) >= limit:
                break
            quiet = quiet + 1 if len(found) == before else 0
            if quiet >= 2:
                break
            driver.scrolled()
            driver.execute_script('window.scrollBy(0, window.innerHeight * 2)')
            time.sleep(SETTLE)
        return {'albums': list(found.values())[:limit], 'title': title}
    return accounts_browsers.read_page('facebook', 'https://www.facebook.com/%s/photos_albums' % handle, reader,
                                       tool='account_posts')


def album_name(text):
    """('Launch day', 24) from the album link's words 'Launch day\\n24 items' (any language)."""
    lines = [line.strip() for line in (text or '').split('\n') if line.strip()]
    glued = re.match(r'^(.*\D)(\d[\d\s.,\u202f\u00a0]*\s*[^\d\s][^\d]*)$', lines[-1]) if len(lines) == 1 else None
    if glued:       # 'Photos de couverture315 éléments': the name and the count on one line
        lines = [glued.group(1).strip(), glued.group(2).strip()]
    count = None
    if lines and re.match(r'^[\d\s.,  ]+\D*$', lines[-1]) and len(lines) > 1:
        digits = re.sub(r'\D', '', re.match(r'^([\d\s.,\u202f\u00a0]+)', lines[-1]).group(1))
        count = int(digits) if digits else None
        lines = lines[:-1]
    return ' '.join(lines), count


def own(handle, page):
    """Whether a post read from a search is the page's own: its author links to the page, or bears its name."""
    def keep(post):
        path = urlparse(post.get('author_href') or '').path.strip('/').split('/')[0].lower()
        return path == handle.lower() or timed_words.fold(post.get('author') or '') == timed_words.fold(page)
    return keep


def recent(handle, page, limit):
    """The page's recent posts, from Facebook's post search for its name (its timeline does not load hidden):
    only the posts whose author is the page."""
    return social_reading.reply('account_posts', {'account': '@' + handle, 'site': 'facebook', 'limit': limit},
                                facebook_posts.search_url(page, True), limit,
                                'recent posts of %s on Facebook (found by searching its name: Facebook\'s order, '
                                'not the timeline\'s)' % page, 'facebook', keep=own(handle, page))


def reply(handle, limit):
    """The reply of account_posts(site='facebook'): the page's recent posts (from a search for its name) and its
    albums, each a result to download whole."""
    limit = max(1, min(int(limit or 20), 100))
    found = read(handle, limit)
    page = facebook_photos.clean_title(found['title']) or handle
    try:
        posts = recent(handle, page, limit)
    except ToolError as e:
        posts = ['Its recent posts were not read: %s' % e]
    return posts + albums_reply(handle, limit, found, page)


def albums_reply(handle, limit, found, page):
    records = []
    for album in found['albums']:
        name, count = album_name(album['text'])
        record = {'type': 'post', 'site': 'facebook.com', 'kind': 'album', 'title': name or '(an album)',
                  'url': 'https://www.facebook.com/media/set/?set=%s&type=3' % album['set'], 'text': name,
                  'author': page, 'handle': '@' + handle, 'published': '', 'counts': {}, 'media': [],
                  'query': '@' + handle, 'picture': album['cover'] or None,
                  'details': 'album%s' % (' of %d photos' % count if count is not None else '')}
        if count is not None:
            record['photo_count'] = count
        state.session.new_id('post', record)
        record['do_not_show'] = privacy.record_flags(record)
        records.append(record)
    result_cards.thumbnails(records)
    search = result_cards.finish('account_posts', {'account': '@' + handle, 'site': 'facebook', 'limit': limit}, records)
    if not records:
        return ['No albums on %s\'s page (%s; read signed in). Facebook\'s page timeline does not load in the hidden '
                'browser: its recent posts above come from a search for its name.' % (page, 'its albums tab held none')]
    lines = ['%d albums of %s on Facebook (read signed in; search %s). Facebook\'s page timeline does not load in '
             'the hidden browser, so a page\'s albums are listed instead (a past event is usually one):'
             % (len(records), page, search)]
    for record in records:
        lines.append('%s  %s · %s' % (record['id'], record['title'], record['details']))
        lines.append('      %s' % record['url'])
    lines.append('download(["post-..."]) saves every photo of an album at full size, in order (about 2 s a photo: '
                 'background=True for a large one).')
    return ['\n'.join(lines)]
