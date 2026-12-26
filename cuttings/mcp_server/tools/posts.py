"""search_posts / account_posts: posts on social sites, read through each site's own browser - signed in where
the site needs it (X, Facebook), logged out where it does not (TikTok)."""

from mcp.server.mcpserver.exceptions import ToolError

from cuttings.browser import accounts
from cuttings.mcp_server import app, facebook_pages, social_reading


def _site(site):
    key = accounts.site_key(site)
    if key not in social_reading.READERS:
        raise ToolError('Reading posts works on: %s (not %r).' % (', '.join(sorted(social_reading.READERS)), site))
    return key


@app.server.tool(structured_output=False)
def search_posts(query: str, site: str = 'x', latest: bool = True, limit: int = 20) -> list:
    """Search posts on a social site. site='x': X search, read signed in (sign_in("x") first: it is closed to
    logged-out visitors); query takes X's operators (from:NASA, "exact words", since:2026-12-01, filter:media,
    lang:fr); latest=True gives the newest first (X's Latest tab), False its Top posts. site='tiktok': TikTok's
    video search, read logged out (no account needed); about 12 videos a search (TikTok shows logged-out
    visitors no more), in TikTok's own order. site='facebook': Facebook's post search, read signed in
    (sign_in("facebook") first), in Facebook's own order (latest is not a choice there); dates as Facebook
    writes them, in the tool account's language. A Facebook post with photos says how many: download(["post-N"])
    saves every one at full size; a post with only text has no address of its own there. limit: 1-100; pages are scrolled at a calm pace (each load counts
    toward the site's hourly limit, see session_status). Each post is a result (post-N) with its author, time,
    text and counts; its pictures (img-N, full size) and video (vid-N) are results too, so download(["post-N"])
    saves them. Ads and protected accounts' posts are left out. Citation shot: screenshot(<its address>, mode="post")."""
    key = _site(site)
    if not (query or '').strip():
        raise ToolError('Give the words to search for.')
    reader = social_reading.READERS[key]
    asked = dict(query=query, latest=latest, limit=limit, site=key)
    order = {'x': 'latest' if latest else 'top', 'tiktok': 'videos'}.get(key, "Facebook's order")
    return social_reading.reply('search_posts', asked, reader.search_url(query.strip(), latest), limit,
                                'posts on %s for %r (%s)' % (accounts.SITES[key]['name'], query, order), key)


@app.server.tool(structured_output=False)
def account_posts(account: str, site: str = 'x', limit: int = 20, replies: bool = False) -> list:
    """An account's latest posts on a social site, as its page shows them (pinned posts first, reposts marked).
    site='x' (read signed in), 'tiktok' (read logged out) or 'facebook' (read signed in; a page's timeline does not
    load in the hidden browser): its recent posts, found by searching its name and keeping its own, then its
    ALBUMS, each a result whose download saves every photo. account: 'NASA', '@NASA' or its address on the
    site. replies=True also lists its replies (X only). limit: 1-100. Results as search_posts gives them."""
    key = _site(site)
    reader = social_reading.READERS[key]
    handle = reader.handle_of(account)
    if not handle:
        raise ToolError('%r is not a %s account: give its @handle or its address.' % (account, accounts.SITES[key]['name']))
    if key == 'facebook':
        return facebook_pages.reply(handle, limit)
    asked = dict(account='@' + handle, limit=limit, replies=replies, site=key)
    return social_reading.reply('account_posts', asked, reader.timeline_url(handle, replies), limit,
                                'posts of @%s on %s%s' % (handle, accounts.SITES[key]['name'],
                                                         ' with replies' if replies and key == 'x' else ''), key)
