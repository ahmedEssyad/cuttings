"""Posts on X as the signed-in browser shows them (search and timelines): what each post is, read from the page.
No network here; mcp_server/x_reading.py loads the pages.

Measured 10 Dec 2026 (signed in, hidden window): each post is an article[data-testid="tweet"]; its own
link is the <a> around its <time datetime>; author in [data-testid="User-Name"], text in
[data-testid="tweetText"], pictures in [data-testid="tweetPhoto"] img (pbs.twimg.com, name=small|medium),
counts in the aria-label of the reply / retweet / like buttons. The timeline keeps about 10 posts in the
page at once and loads more as it is scrolled, also in a hidden window: posts are collected while
scrolling. A quoted post sits inside the quoting one in a div[role=link]: its pictures, video and text are
not the quoting post's."""

import datetime
import re
from urllib.parse import quote, urlparse

HANDLE = re.compile(r'^[A-Za-z0-9_]{1,15}$')

READ_JS = r"""
return Array.from(document.querySelectorAll('article[data-testid="tweet"]')).map(function (a) {
  var own = function (el) { return el && !el.closest('div[role="link"]'); };
  var textOf = function (el) {        // the whole text: links' hidden parts and emoji pictures included
    if (!el) { return ''; }
    var copy = el.cloneNode(true);
    copy.querySelectorAll('img[alt]').forEach(function (i) { i.replaceWith(document.createTextNode(i.alt)); });
    return copy.textContent;
  };
  var time = Array.from(a.querySelectorAll('a[href*="/status/"] time')).filter(own)[0];
  var name = a.querySelector('[data-testid="User-Name"]');
  var text = Array.from(a.querySelectorAll('[data-testid="tweetText"]')).filter(own)[0];
  var social = a.querySelector('[data-testid="socialContext"]');
  var label = function (id) { var b = a.querySelector('[data-testid="' + id + '"]'); return b ? (b.getAttribute('aria-label') || '') : ''; };
  var views = a.querySelector('a[href$="/analytics"]');
  var video = Array.from(a.querySelectorAll('[data-testid="videoPlayer"], [data-testid="videoComponent"]')).filter(own)[0];
  return {
    link: time ? time.parentElement.getAttribute('href') : '', time: time ? time.dateTime : '',
    name: name ? name.innerText : '', text: textOf(text), social: social ? social.innerText : '',
    photos: Array.from(a.querySelectorAll('[data-testid="tweetPhoto"] img')).filter(own).map(function (i) { return i.src; }),
    video: !!video, poster: video && video.querySelector('video') ? video.querySelector('video').poster : '',
    locked: !!a.querySelector('[data-testid="icon-lock"], svg[aria-label="Protected account"]'),
    quoted: !!a.querySelector('div[role="link"] [data-testid="User-Name"]'),
    cut: !!a.querySelector('[data-testid="tweet-text-show-more-link"]'),
    ad: Array.from(a.querySelectorAll('span')).some(function (s) { return s.innerText === 'Ad' || s.innerText === 'Promoted'; }),
    replies: label('reply'), reposts: label('retweet'), likes: label('like'),
    views: views ? (views.getAttribute('aria-label') || '') : ''
  };
});
"""

# what a page says when it holds no posts to read
EMPTY_JS = r"""
var t = (document.querySelector('[data-testid="primaryColumn"]') || document.body || {innerText: ''}).innerText || '';
var signs = ['No results for', 'This account doesn’t exist', "This account doesn't exist", 'Account suspended',
             'These posts are protected', 'hasn’t posted', "hasn't posted", 'Something went wrong'];
for (var i = 0; i < signs.length; i++) { if (t.indexOf(signs[i]) >= 0) { return signs[i]; } }
return '';
"""


def handle_of(account):
    """'NASA' from 'NASA', '@NASA' or an x.com / twitter.com profile address; None when it is not one."""
    account = (account or '').strip()
    if account.startswith(('http://', 'https://')):
        host = (urlparse(account).hostname or '').lower()
        if not (host in ('x.com', 'twitter.com') or host.endswith(('.x.com', '.twitter.com'))):
            return None
        account = (urlparse(account).path or '').strip('/').split('/')[0]
    account = account.lstrip('@')
    return account if HANDLE.match(account) and account.lower() not in ('home', 'search', 'explore', 'i') else None


def search_url(query, latest=True):
    return 'https://x.com/search?q=%s&src=typed_query%s' % (quote(query, safe=''), '&f=live' if latest else '')


def timeline_url(handle, replies=False):
    return 'https://x.com/%s%s' % (handle, '/with_replies' if replies else '')


def number(label):
    """1234 from '1,234 Likes. Like'; 0 from 'Like' (nobody yet); None from ''."""
    if not label:
        return None
    found = re.match(r'\s*([\d,.   ]+)', label)
    if not found:
        return 0
    digits = re.sub(r'\D', '', found.group(1))
    return int(digits) if digits else 0


def original(picture):
    """The full-size address of an X picture (name=orig) - the page shows small or medium copies."""
    if 'pbs.twimg.com/media/' not in (picture or ''):
        return picture
    if re.search(r'[?&]name=\w+', picture):
        return re.sub(r'([?&]name=)\w+', r'\1orig', picture)
    return picture + ('&' if '?' in picture else '?') + 'name=orig'


def picture_format(picture):
    found = re.search(r'[?&]format=(\w+)', picture or '') or re.search(r'\.(jpg|jpeg|png|webp|gif)(?:\?|$)', picture or '')
    return found.group(1).lower() if found else ''


def when(stamp):
    """'2026-12-07 14:02 UTC' from X's ISO time."""
    try:
        moment = datetime.datetime.strptime(stamp[:19], '%Y-%m-%dT%H:%M:%S')
    except (TypeError, ValueError):
        return ''
    return moment.strftime('%Y-%m-%d %H:%M UTC')


def clean_text(text):
    """A post's text with its links whole: X shows them cut ('nasa.gov/RomanFirstImag…') with the rest hidden in
    the page; read whole, only X's trailing ellipsis is left to drop."""
    return re.sub(r'(https?://\S+?)\u2026', r'\1', (text or '').strip())


def parse(raw):
    """One post from what READ_JS read, or None when the article is not a post (no link of its own)."""
    link = (raw or {}).get('link') or ''
    parts = link.strip('/').split('/')
    if len(parts) < 3 or parts[1] != 'status' or not parts[2].isdigit():
        return None
    lines = [line.strip() for line in (raw.get('name') or '').split('\n') if line.strip()]
    return {
        'url': 'https://x.com/%s/status/%s' % (parts[0], parts[2]), 'handle': '@' + parts[0],
        'author': lines[0] if lines and not lines[0].startswith('@') else parts[0],
        'published': when(raw.get('time')), 'text': clean_text(raw.get('text')),
        'pinned': 'pinned' in (raw.get('social') or '').lower(), 'text_cut': bool(raw.get('cut')),
        'photos': [original(p) for p in raw.get('photos') or [] if 'pbs.twimg.com/media/' in p],
        'thumbs': [p for p in raw.get('photos') or [] if 'pbs.twimg.com/media/' in p],
        'video': bool(raw.get('video')), 'poster': raw.get('poster') or '',
        'protected': bool(raw.get('locked')), 'ad': bool(raw.get('ad')), 'quotes_a_post': bool(raw.get('quoted')),
        'repost_by': (raw.get('social') or '').replace(' reposted', '').strip() if 'reposted' in (raw.get('social') or '') else '',
        'counts': dict((key, value) for key, value in (
            ('replies', number(raw.get('replies'))), ('reposts', number(raw.get('reposts'))),
            ('likes', number(raw.get('likes'))), ('views', number(raw.get('views')))) if value is not None),
    }
