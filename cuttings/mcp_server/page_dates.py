"""When an article was published, from what the page states - not from any date somewhere in its HTML.

trafilatura's date search goes on, when the page states none, to any date in the HTML: a cache stamp ("Page cached
by LiteSpeed Cache on 2026-12-21 18:39") made a 2019 presidency statement on mithak.com read as published the day it
was read. A date is taken only when the page states it (its meta tags, structured data, a <time> or a dated address:
htmldate without its extensive search). Else, for a WordPress site, the site's own public record of the post
(/wp-json/wp/v2/posts/<id>, the id from the page's shortlink - no sign-in, no token); else the date is unknown and
the reply says so."""

import datetime
import json
import re
from urllib.parse import urlsplit

from cuttings.mcp_server import state
from cuttings.search.images.settings import DEFAULT_USER_AGENT

POST_ID = re.compile(r"<link[^>]+rel=['\"]shortlink['\"][^>]+href=['\"][^'\"]*[?&]p=(\d+)|"
                     r"<body[^>]+class=['\"][^'\"]*\bpostid-(\d+)", re.I)


def stated(html):
    """The publication date the page itself states (YYYY-MM-DD), or None."""
    try:
        from htmldate import find_date
        return find_date(html, extensive_search=False, original_date=True)
    except Exception:
        return None


def post_id(html):
    found = POST_ID.search(html or '')
    return (found.group(1) or found.group(2)) if found else None


def wordpress_date(url, html, fetch=None):
    """The date of the post in the site's own WordPress record, or None."""
    number = post_id(html)
    if not number:
        return None
    parts = urlsplit(url)
    address = '%s://%s/wp-json/wp/v2/posts/%s?_fields=date,link' % (parts.scheme or 'https', parts.netloc, number)
    try:
        answer = (fetch or _fetch)(address)
        found = json.loads(answer).get('date') or ''
        return datetime.date.fromisoformat(found[:10]).isoformat()
    except Exception:
        return None


def _fetch(address):
    return state.session.images.open_url(address, DEFAULT_USER_AGENT, 15, retries=1).read(200000).decode('utf-8', 'replace')


def article_date(html, url, extracted, meta_published=None, fetch=None):
    """(date or None, note): the article's publication date and, when it is not the page's own, why."""
    own = stated(html) or meta_published or None
    if own:
        return own, ''
    found = wordpress_date(url, html, fetch)
    if found:
        return found, ('Date from the site\'s own record of the post (WordPress); the page shows no publication date%s.'
                       % (' (the only date in it, %s, is not the article\'s)' % extracted if extracted and extracted != found
                          else ''))
    if extracted:
        return None, ('DATE UNKNOWN: the page states no publication date - the only date found in it, %s, is not the '
                      'article\'s (a cache or page stamp). Do not present it as current until its date is confirmed '
                      'elsewhere (another outlet, the search date).' % extracted)
    return None, 'DATE UNKNOWN: the page states no publication date; confirm it elsewhere before presenting it as current.'
