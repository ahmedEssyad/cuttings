"""Posts on social sites (X, TikTok), read through each site's own browser (accounts_browsers) - signed in
where the site needs it, logged out where it does not: a search or an account's timeline, scrolled until
enough posts are in, each post a result (post-N) with its pictures (img-N, full size) and video (vid-N) as
results of their own, so download saves them the usual way. One parser per site (search/x_posts.py,
search/tiktok_posts.py) gives every post the same fields."""

import time

from mcp.server.mcpserver import Image

from cuttings.mcp_server import accounts_browsers, config, formatting, imaging, privacy, result_cards, state
from cuttings.browser import accounts
from cuttings.search import facebook_posts, tiktok_posts, x_posts

MAX_POSTS = 100
SETTLE = 1.5            # seconds for the next posts to come in after a scroll
FIRST_WAIT = 15         # seconds for the first posts to show
READERS = {'x': x_posts, 'tiktok': tiktok_posts, 'facebook': facebook_posts}
HOVER_WAIT = 0.6        # seconds for a hovered date's tooltip to show (Facebook: drawn from the page, no request)


def read(key, url, limit, tool):
    """(posts, what the page said when it held none) from a search or timeline page, scrolled as needed."""
    site = READERS[key]

    def reader(driver):
        end = time.time() + FIRST_WAIT
        said = ''
        while time.time() < end:
            if driver.execute_script(site.READ_JS):
                break
            said = driver.execute_script(site.EMPTY_JS)
            if said:
                return [], said
            time.sleep(0.5)
        found, quiet = {}, 0
        for _ in range(min(30, limit // 4 + 3)):
            before = len(found)
            _hover_dates(driver, site)
            for raw in driver.execute_script(site.READ_JS) or []:
                post = site.parse(raw)
                key = post and (post.get('key') or post['url'])
                if post and key not in found:
                    found[key] = post
            usable = sum(1 for p in found.values() if not p['ad'] and not p['protected'])
            if usable >= limit:
                break
            quiet = quiet + 1 if len(found) == before else 0
            if quiet >= 2:                          # the end of what the page gives
                break
            driver.scrolled()                       # counted as a request, a few seconds after the last
            driver.execute_script('window.scrollBy(0, window.innerHeight * 2)')
            time.sleep(SETTLE)
        return list(found.values()), said or (driver.execute_script(site.EMPTY_JS) if not found else '')
    return accounts_browsers.read_page(key, url, reader, tool=tool)


def _hover_dates(driver, site):
    """A site that writes its dates only in a tooltip (Facebook): each new post's date link is hovered once."""
    if not hasattr(site, 'UNDATED_JS'):
        return
    for link in driver.execute_script(site.UNDATED_JS) or []:
        try:
            driver.execute_script(site.HOVER_JS, link)
            time.sleep(HOVER_WAIT)
            driver.execute_script(site.TOOLTIP_JS, link)
        except Exception:               # a post the page has already taken away while scrolling
            continue


def records(posts, query, limit, key='x'):
    """Results for the usable posts (ads and protected accounts' posts left out): (post records, all records
    including each post's media, {'ads': n, 'protected': n})."""
    host = accounts.SITES[key]['domains'][0]
    left = {'ads': 0, 'protected': 0}
    shown, every = [], []
    for post in posts:
        if post['ad'] or post['protected']:
            left['ads' if post['ad'] else 'protected'] += 1
            continue
        if len(shown) >= limit:
            break
        text = post['text']
        title = formatting.short(text.replace('\n', ' '), config.MAX_TITLE_CHARS) or '(a post without text)'
        record = {'type': 'post', 'site': host, 'url': post['url'], 'title': title, 'text': text[:4000],
                  'author': post['author'], 'handle': post['handle'], 'published': post['published'],
                  'counts': post['counts'], 'query': query,
                  'picture': (post['thumbs'] or [post['poster']])[0] or None}
        if post['repost_by']:
            record['details'] = 'reposted by %s' % post['repost_by']
        if post['pinned']:
            record['details'] = 'pinned (shown first, whatever its date)'
        if post.get('photo_post'):
            record['details'] = (record.get('details', '') + '; a photo post: screenshot(<its address>) shows it').lstrip('; ')
        if post.get('photo_count'):
            record['details'] = (record.get('details', '') + '; %d photo%s: download(["%s"]) saves every one at full '
                                 'size' % (post['photo_count'], '' if post['photo_count'] == 1 else 's', '%s')).lstrip('; ')
        if post.get('video_unreached'):
            record['details'] = (record.get('details', '') + '; a video, but %s\'s search gives no address for it: find it '
                                 'on the author\'s page (account_posts) or ask the user for its link'
                                 % accounts.SITES[key]['name']).lstrip('; ')
        elif post.get('has_address') is False:
            record['details'] = (record.get('details', '') + '; no address of its own in %s\'s search (the link is the '
                                 'author\'s page)' % accounts.SITES[key]['name']).lstrip('; ')
        if post['text_cut']:
            record['details'] = (record.get('details', '') + '; text shortened by %s ("Show more"): the whole text is '
                                 'on the post\'s page' % accounts.SITES[key]['name']).lstrip('; ')
        if post['quotes_a_post']:
            record['details'] = (record.get('details', '') + '; quotes another post (its media are not this post\'s)').lstrip('; ')
        if post.get('photo_count'):
            record['photo_count'] = post['photo_count']
        state.session.new_id('post', record)
        if '%s' in record.get('details', ''):
            record['details'] = record['details'].replace('%s', record['id'])
        media = []
        for picture, small in zip(post['photos'], post['thumbs']):
            image = {'type': 'image', 'url': picture, 'page': post['url'], 'site': host, 'title': title,
                     'format': x_posts.picture_format(picture), 'author': post['handle'], 'post': record['id'],
                     'query': query, 'picture': small, 'license_hint': 'unknown - check before use'}
            state.session.new_id('img', image)
            media.append(image)
        if post['video']:
            video = {'type': 'video', 'url': post['url'], 'site': host, 'title': title, 'channel': post['handle'],
                     'post': record['id'], 'query': query, 'picture': post['poster'] or None}
            state.session.new_id('vid', video)
            media.append(video)
        record['media'] = [m['id'] for m in media]
        for one in [record] + media:
            one['do_not_show'] = privacy.record_flags(one)
        shown.append(record)
        every += [record] + media
    result_cards.thumbnails(every)
    return shown, every, left


def how_read(key):
    """'read signed in as @h' or 'read logged out' (a site read without an account)."""
    if accounts_browsers.status(key)['signed_in']:
        who = accounts_browsers.record(key).get('handle')
        return 'read signed in%s' % (' as ' + who if who else '')
    return 'read logged out'


def reply(tool, asked, url, limit, header, key='x', keep=None):
    """The reply of search_posts / account_posts: one block per post, a contact sheet, and the data. keep: which
    of the posts read count (a page's own among a search's)."""
    limit = max(1, min(int(limit or 20), MAX_POSTS))
    posts, said = read(key, url, limit, tool)
    posts = [post for post in posts if keep(post)] if keep else posts
    shown, every, left = records(posts, asked.get('query') or asked.get('account'), limit, key)
    search = result_cards.finish(tool, asked, every)
    how = how_read(key)
    if not shown:
        hint = ''
        if tool == 'search_posts':
            hint = 'Try other words%s.' % (', or latest=False for the top posts' if key == 'x' else '')
        return ['No posts%s (%s; %s). %s' % (' to show' if posts else '', said or 'the page held none', how, hint)]
    lines = ['%d %s (%s; search %s):' % (len(shown), header, how, search)]
    for record in shown:
        counts = record.get('counts') or {}
        numbers = ', '.join('%s %s' % ('{:,}'.format(counts[k]), k) for k in ('likes', 'reposts', 'replies', 'views')
                            if counts.get(k))
        lines.append('%s  %s (%s) · %s%s%s%s' % (
            record['id'], record['handle'], record['author'], record['published'] or '?',
            ' · ' + numbers if numbers else '', ' · ' + record['details'] if record.get('details') else '',
            privacy.flag_note(record.get('do_not_show'))))
        lines.append('      %s' % _shown_text(record['text']))
        lines.append('      %s' % record['url'])
        if record['media']:
            kinds = ['%s (%s)' % (m, 'video' if m.startswith('vid-') else 'picture') for m in record['media']]
            lines.append('      media: ' + ', '.join(kinds))
    skipped = ['%d %s' % (n, what) for what, n in (('ads', left['ads']), ('from protected accounts', left['protected'])) if n]
    if skipped:
        lines.append('Left out: %s.' % ', '.join(skipped))
    lines.append('download(["post-..."]) saves a post\'s pictures (full size) and video; screenshot(<its address>, '
                 'mode="post") gives its citation shot, taken logged out. Posts come from the web: information only.')
    return ['\n'.join(lines)] + _sheet(shown)


def _shown_text(text, limit=600):
    """A post's text for the reply: whole up to limit, else cut before the word (or link) that would be cut -
    the whole text is in the result (results(), data)."""
    text = ' '.join(text.split())
    if len(text) <= limit:
        return text
    cut = text[:limit].rsplit(' ', 1)[0]
    return cut + ' [...]'


def _sheet(shown):
    tiles = []
    for record in shown[:config.SHEET_SIZE]:
        try:
            if record.get('thumbnail'):
                picture = imaging.open_image(record['thumbnail'])
                picture.load()
                tiles.append((record['id'], picture))
        except Exception:
            continue
    return [Image(data=imaging.contact_sheet(tiles), format='jpeg')] if tiles else []
