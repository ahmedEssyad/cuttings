"""A post an X account wrote, found by its words or its day through the signed-in X search, for a capture the
logged-out profile page cannot give: X shows logged-out visitors only a few recent posts (a client looked for
Elon Musk's 14 Dec post five days later and got "no post found"). The post's own page is then captured as
usual, logged out - it shows the post itself."""

import datetime
from urllib.parse import urlparse

from mcp.server.mcpserver.exceptions import ToolError

from cuttings.mcp_server import accounts_browsers, social_reading
from cuttings.media import timed_words
from cuttings.search import x_posts

LOOK_AT = 10            # posts of the search looked at


def profile_handle(url):
    """'elonmusk' for an X profile address (x.com/elonmusk), else None: a post's own address is not a profile."""
    handle = x_posts.handle_of(url)
    path = [part for part in (urlparse(url or '').path or '').split('/') if part]
    return handle if handle and len(path) == 1 else None


def possible(url, contains, day):
    """True when a post on this profile can be looked up signed in."""
    return bool(profile_handle(url) and (contains or day) and accounts_browsers.status('x')['signed_in'])


def query(handle, contains, day):
    """X's search words for the post: its account, its words as a phrase, its day (since/until)."""
    words = ['from:%s' % handle]
    if contains:
        words.append('"%s"' % contains.replace('"', ' ').strip())
    try:
        start = datetime.date.fromisoformat((day or '').strip())
        words += ['since:%s' % start.isoformat(), 'until:%s' % (start + datetime.timedelta(days=1)).isoformat()]
    except ValueError:
        pass
    return ' '.join(words)


def pick(posts, contains, day):
    """The first post (the search's order: newest first) with the words and on the day asked, or None."""
    wanted = timed_words.fold(contains or '')
    for post in posts:
        if post.get('ad') or post.get('protected'):
            continue
        if wanted and wanted not in timed_words.fold(post.get('text') or ''):
            continue
        if day and not str(post.get('published') or '').startswith(day.strip()):
            continue
        return post
    return None


def find(url, contains, day):
    """(the post's own address, None) or (None, why it was not found) - through the signed-in X search."""
    handle = profile_handle(url)
    try:
        posts, said = social_reading.read('x', x_posts.search_url(query(handle, contains, day)), LOOK_AT, 'screenshot')
    except ToolError as e:
        return None, 'the signed-in X search could not be read now (%s)' % e
    post = pick(posts, contains, day)
    if post:
        return post['url'], None
    return None, 'the signed-in X search for %s found no such post either%s' % (
        query(handle, contains, day), ' (X said: %s)' % said if said else '')


def hint(url):
    """What the user can do when a logged-out profile page does not show the post."""
    if profile_handle(url) and not accounts_browsers.status('x')['signed_in']:
        return ('X shows logged-out visitors only a few recent posts: sign_in("x") once, and this call then finds '
                'older posts through the signed-in X search')
    return 'the site may only show older posts to logged-in visitors'
