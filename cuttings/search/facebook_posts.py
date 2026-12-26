"""Facebook posts as its search and a page's timeline show them to a signed-in visitor (no network here).

Measured 14 Dec 2026 (signed in, hidden Chrome): search/posts/?q= lists posts as the children of
div[role=feed] (no role=article on them). Each holds its author's link (name and page), the text
([data-ad-preview=message], cut with a "See more" button), its photos as viewer links of the set
'pcb.<post>' (the last tile "+N"), or a <video>. The post's own link points back to the search ('__cft__')
and its date is written in scrambled letters; hovering the date link shows the exact date in a tooltip
("Jeudi 2 avril 2026 à 15:20", in the account's language: no request is made). facebook.com/<pcb number>
opens the post that first published the photos (a share opens the original). Clicking a result in the
hidden browser does not open the post, so posts without photos or a video link have no address here."""

import re
from urllib.parse import quote, urlparse

from cuttings.search import facebook_photos

HANDLE = re.compile(r'^[A-Za-z0-9.\-]{2,80}$')
NOT_PAGES = ('search', 'photo', 'photo.php', 'watch', 'reel', 'groups', 'events', 'media', 'profile.php',
             'permalink.php', 'story.php', 'share', 'hashtag', 'login', 'marketplace', 'gaming')

ITEMS = r"""
function cuttingsItems() {
  var feed = document.querySelector('div[role="feed"]');
  var items = feed ? Array.from(feed.children) : [];
  if (!items.length) items = Array.from(document.querySelectorAll('div[role="article"]')).filter(function(a){
    return !a.parentElement.closest('div[role="article"]'); });
  return items.filter(function(k){ return k.querySelector('a[href]') && (k.innerText || '').trim(); });
}
function cuttingsDateLink(k) {
  var message = k.querySelector('[data-ad-preview="message"], [data-ad-comet-preview="message"]');
  return Array.from(k.querySelectorAll('a[href]')).find(function(a){
    var r = a.getBoundingClientRect();
    if (!(r.width > 0 && r.height > 0) || a.querySelector('img, svg image')) return false;
    if (/fbid=|\/photos\/|\/videos\/|\/reel\//.test(a.href) || /traduction|translation|translate/i.test(a.innerText)) return false;
    if (message && !(a.compareDocumentPosition(message) & Node.DOCUMENT_POSITION_FOLLOWING)) return false;
    return /\/search\/|\/posts\/|story_fbid|permalink/.test(a.href) || /͏/.test(a.innerText);
  });
}
"""

# the date links of posts not dated yet (each is hovered once, then marked)
UNDATED_JS = ITEMS + r"""
return cuttingsItems().filter(function(k){ return !k.hasAttribute('data-cuttings-when'); }).slice(0, 40)
  .map(function(k){ k.setAttribute('data-cuttings-when', ''); return cuttingsDateLink(k); }).filter(Boolean);
"""

# hover the date link (arguments[0]) as a mouse does, and keep what its tooltip says on the post
HOVER_JS = r"""
var link = arguments[0];
['pointerover', 'mouseover', 'mouseenter'].forEach(function(n){ link.dispatchEvent(new MouseEvent(n, {bubbles: true})); });
"""
TOOLTIP_JS = r"""
var link = arguments[0], tips = document.querySelectorAll('[role="tooltip"]');
var said = tips.length ? (tips[tips.length - 1].innerText || '').trim() : '';
['pointerout', 'mouseout', 'mouseleave'].forEach(function(n){ link.dispatchEvent(new MouseEvent(n, {bubbles: true})); });
var post = link.closest('[data-cuttings-when]');
if (post && said) post.setAttribute('data-cuttings-when', said);
return said;
"""

READ_JS = ITEMS + r"""
function words(e) {
  if (!e) return '';
  var copy = e.cloneNode(true);
  copy.querySelectorAll('[role="button"]').forEach(function(b){ b.remove(); });
  copy.querySelectorAll('img[alt]').forEach(function(i){ i.replaceWith(i.alt); });
  return (copy.textContent || '').replace(/\s+/g, ' ').replace(/[\s·…]+$/, '').trim();
}
return cuttingsItems().map(function(k){
  var author = Array.from(k.querySelectorAll('h2 a[href], h3 a[href], h4 a[href], strong a[href], a[href]')).find(function(a){
    return (a.innerText || '').trim() && !/\/search\/|fbid=|\/photos\/|\/videos\/|\/reel\//.test(a.href) && !/͏/.test(a.innerText); });
  var message = k.querySelector('[data-ad-preview="message"], [data-ad-comet-preview="message"]');
  var more = message && Array.from(message.querySelectorAll('[role="button"]')).some(function(b){ return /voir plus|see more|ver más|mehr ansehen|عرض المزيد/i.test(b.innerText); });
  var photos = Array.from(k.querySelectorAll('a[href*="fbid="], a[href*="/photos/"]')).filter(function(a){ return a.querySelector('img'); });
  var plus = photos.map(function(a){ return (a.innerText || '').trim(); }).find(function(t){ return /^\+\s*\d+/.test(t); }) || '';
  var date = cuttingsDateLink(k);
  var videoLink = Array.from(k.querySelectorAll('a[href*="/videos/"], a[href*="/reel/"], a[href*="/watch"]'))
    .map(function(a){ return a.href; })[0] || '';
  var video = k.querySelector('video');
  return {author: author ? author.innerText.trim() : '', author_href: author ? author.href : '',
          text: words(message) || '', more: !!more, photo_links: photos.map(function(a){ return a.href; }),
          thumbs: photos.map(function(a){ var i = a.querySelector('img'); return i.currentSrc || i.src; }),
          plus: plus, when: k.getAttribute('data-cuttings-when') || '', date_href: date ? date.href : '',
          video: !!video || !!videoLink, video_link: videoLink, poster: video ? (video.poster || '') : '',
          ad: /^(sponsoris|sponsored|publicidad|gesponsert)/i.test(((date && date.innerText) || '').replace(/[͏\s]/g, ''))};
});
"""

EMPTY_JS = r"""
var t = document.body ? document.body.innerText : '';
var m = t.match(/(Aucun résultat[^\n]*|We didn't find any results[^\n]*|No results[^\n]*|This content isn't available[^\n]*|Ce contenu n.est pas disponible[^\n]*)/i);
return m ? m[1] : '';
"""


def handle_of(account):
    """'NASA' from 'NASA', '@NASA', 'facebook.com/NASA' or its address; None for anything else."""
    text = (account or '').strip()
    if facebook_photos.on_facebook(text) or text.startswith(('facebook.com', 'www.facebook.com', 'm.facebook.com')):
        path = urlparse(text if '://' in text else 'https://' + text).path.strip('/').split('/')
        text = path[0] if path else ''
    text = text.lstrip('@')
    if not HANDLE.match(text) or text.lower() in NOT_PAGES:
        return None
    return text


def search_url(query, latest=True):
    """Facebook's post search (its order: Facebook's own; latest is not a choice there)."""
    return 'https://www.facebook.com/search/posts/?q=%s' % quote(query)


def timeline_url(handle, replies=False):
    return 'https://www.facebook.com/%s' % quote(handle)


def _page(address):
    """A page's address without Facebook's tracking: 'https://www.facebook.com/NASA'."""
    parts = urlparse(address or '')
    if not facebook_photos.on_facebook(address):
        return ''
    if parts.path.rstrip('/') == '/profile.php':
        found = re.search(r'(?:^|&)id=(\d+)', parts.query)
        return 'https://www.facebook.com/profile.php?id=%s' % found.group(1) if found else ''
    first = parts.path.strip('/').split('/')[0]
    return 'https://www.facebook.com/%s' % first if first and first.lower() not in NOT_PAGES else ''


def post_address(raw):
    """The post's own address: the date link when it is one (a page's timeline), else the post of its photos
    (facebook.com/<pcb number>), else its video's address, else ''."""
    date = _clean(raw.get('date_href'))
    if facebook_photos.kind(date) == 'post':
        return date
    links = [_clean(link) for link in raw.get('photo_links') or []]
    for link in links:
        found = facebook_photos.set_of(link)
        if found.startswith('pcb.'):
            return 'https://www.facebook.com/%s' % found[4:]
    if len(links) == 1:
        return links[0]             # one photo (its set is an album or a group's): the photo's own page
    return _clean(raw.get('video_link'))


def _clean(address):
    """Facebook's tracking ('__cft__', '__tn__') taken off an address."""
    return re.sub(r'[?&]__(cft|tn)__.*$', '', address or '')


def photo_count(raw):
    """Photos the post holds: its tiles, the last one's "+N" counting itself (measured: 4 tiles + "+3" = 7)."""
    tiles = len(raw.get('photo_links') or [])
    plus = re.match(r'^\+\s*(\d+)', raw.get('plus') or '')
    return tiles - 1 + int(plus.group(1)) if plus and tiles else tiles


def parse(raw):
    """The post in the fields every site's posts have (x_posts.parse), or None when it is not a post. Its
    photos are not listed one by one: the post's address gives them all at full size (download)."""
    if not raw or not (raw.get('author') or raw.get('text')):
        return None
    page = _page(raw.get('author_href'))
    handle = urlparse(page).path.strip('/') if page else ''
    url = post_address(raw)
    count = photo_count(raw)
    key = url or 'facebook:%s:%s' % (handle, (raw.get('text') or '')[:80])
    return {'url': url or page, 'key': key, 'has_address': bool(url), 'handle': '@' + handle if handle else '',
            'author': raw.get('author') or '', 'page': page, 'published': raw.get('when') or '',
            'text': raw.get('text') or '', 'pinned': False, 'text_cut': bool(raw.get('more')),
            'photos': [], 'thumbs': (raw.get('thumbs') or [])[:1], 'photo_count': count,
            'video': bool(raw.get('video')) and not count and bool(url), 'video_unreached': bool(raw.get('video')) and not url,
            'poster': raw.get('poster') or '',
            'protected': False, 'ad': bool(raw.get('ad')), 'quotes_a_post': False, 'repost_by': '', 'counts': {}}
