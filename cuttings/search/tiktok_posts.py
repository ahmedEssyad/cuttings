"""Videos on TikTok as its pages show them logged out (search's Videos tab, a profile's grid): what each one is,
read from the page. No network here; mcp_server/social_reading.py loads the pages.

Measured 10 Dec 2026 (logged out, hidden window): search?q= (Top tab) answers "Something went wrong"; the
Videos tab search/video?q= lists 12 videos and scrolling loads no more; a profile lists ~15. Each video is a
[data-e2e="search_video-item"] or [data-e2e="user-post-item"] in a #grid-item-container-N, with its link
(/@user/video/ID or /photo/ID), the cover <img> whose alt is the caption (search covers have a real address;
a profile's stay a placeholder until drawn), [data-e2e="video-views"] ("59.3K"), and in search
search-card-video-caption / search-card-user-unique-id. A video's id holds its upload time (id >> 32 = Unix
seconds), so every result has a date though the cards show none."""

import datetime
import re
from urllib.parse import quote, urlparse

HANDLE = re.compile(r'^[A-Za-z0-9_.]{2,24}$')

READ_JS = r"""
return Array.from(document.querySelectorAll('[data-e2e="search_video-item"], [data-e2e="user-post-item"]')).map(function (item) {
  var box = item.closest('[id^="grid-item-container"]') || item.parentElement;
  var link = item.querySelector('a[href*="/video/"], a[href*="/photo/"]');
  var img = item.querySelector('img');
  var pick = function (name) { var el = box.querySelector('[data-e2e="' + name + '"]'); return el ? el.innerText : ''; };
  return {link: link ? link.href : '', alt: img ? (img.alt || '') : '', cover: img && /^https?:/.test(img.src) ? img.src : '',
          views: pick('video-views'), caption: pick('search-card-video-caption') || pick('search-card-desc'),
          user: pick('search-card-user-unique-id'), pinned: /Pinned/.test((item.innerText || '').slice(0, 200)),
          ad: /Sponsored|\bAd\b/.test((box.innerText || '').slice(0, 80))};
});
"""

EMPTY_JS = r"""
var t = (document.body || {innerText: ''}).innerText || '';
var e = document.querySelector('[data-e2e="search-error-title"]');
if (e && !document.querySelector('[data-e2e="search_video-item"]')) { return e.innerText || 'no results'; }
var signs = ['No results found', "Couldn't find this account", 'This account is private', 'No content'];
for (var i = 0; i < signs.length; i++) { if (t.indexOf(signs[i]) >= 0) { return signs[i]; } }
return '';
"""


def handle_of(account):
    """'nasa' from 'nasa', '@nasa' or a tiktok.com profile address; None when it is not one."""
    account = (account or '').strip()
    if account.startswith(('http://', 'https://')):
        host = (urlparse(account).hostname or '').lower()
        if not (host == 'tiktok.com' or host.endswith('.tiktok.com')):
            return None
        first = (urlparse(account).path or '').strip('/').split('/')[0]
        if not first.startswith('@'):
            return None
        account = first
    account = account.lstrip('@')
    return account if HANDLE.match(account) else None


def search_url(query, latest=True):
    """The Videos tab (the Top tab fails logged out). TikTok has no newest-first order on the web."""
    return 'https://www.tiktok.com/search/video?q=%s' % quote(query, safe='')


def timeline_url(handle, replies=False):
    return 'https://www.tiktok.com/@%s' % handle


def number(text):
    """59300 from '59.3K', 3000000 from '3M', 812 from '812'; None from ''."""
    found = re.match(r'\s*([\d.,]+)\s*([KMB]?)', (text or '').upper())
    if not found:
        return None
    try:
        value = float(found.group(1).replace(',', ''))
    except ValueError:
        return None
    return int(round(value * {'': 1, 'K': 1e3, 'M': 1e6, 'B': 1e9}[found.group(2)]))


def posted(video_id):
    """'2026-04-01 22:35 UTC' from a TikTok id (its upper 32 bits are the upload time)."""
    try:
        seconds = int(video_id) >> 32
    except (TypeError, ValueError):
        return ''
    if not 1_400_000_000 < seconds < 4_000_000_000:
        return ''
    return datetime.datetime.fromtimestamp(seconds, datetime.timezone.utc).strftime('%Y-%m-%d %H:%M UTC')


def caption(raw):
    """The caption: the search card's own text, else the cover's alt without TikTok's 'created by ... with
    ...'s original sound' ending."""
    text = (raw.get('caption') or '').strip()
    if not text:
        text = re.sub(r'\s*created by .+? with .+$', '', (raw.get('alt') or '').strip(), flags=re.S)
    return ' '.join(text.replace('\xa0', ' ').split())


def parse(raw):
    """One video (or photo post) from what READ_JS read, or None."""
    path = urlparse((raw or {}).get('link') or '').path.strip('/').split('/')
    if len(path) < 3 or not path[0].startswith('@') or path[1] not in ('video', 'photo') or not path[2].isdigit():
        return None
    handle, kind, number_id = path[0], path[1], path[2]
    views = number(raw.get('views'))
    return {
        'url': 'https://www.tiktok.com/%s/%s/%s' % (handle, kind, number_id), 'handle': handle,
        'author': handle.lstrip('@'), 'published': posted(number_id), 'text': caption(raw),
        'photos': [], 'thumbs': [], 'video': kind == 'video', 'poster': raw.get('cover') or '',
        'protected': False, 'ad': bool(raw.get('ad')), 'quotes_a_post': False, 'repost_by': '',
        'pinned': bool(raw.get('pinned')), 'text_cut': False, 'photo_post': kind == 'photo',
        'counts': {'views': views} if views is not None else {},
    }
