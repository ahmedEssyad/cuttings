"""Facebook's photos as its pages show them to a signed-in visitor (no network here).

Measured 14 Dec 2026 (signed in, hidden Chrome): an album's own page (media/set/?set=a.N) shows a grid of only
part of the album (8 of 24), with thumbnails smaller than the photos. The photo viewer (photo/?fbid=N&set=S)
shows one photo at its full size (Facebook's largest: up to 2048 px, the 'cstp=mx<W>x<H>' in its address), and
its "next" / "previous" buttons change the photo inside the same page (no page load). Walking the viewer both
ways from any photo reaches every photo of the set (20 forward + 4 back = the album's 24), and stops at each
end (the button is there but the photo stays). A post's photos are the set 'pcb.<post>'."""

import re
from urllib.parse import parse_qs, urlparse

HOSTS = ('facebook.com', 'fb.com')
VIDEO_PATHS = re.compile(r'^/(watch|reel|videos)/|/videos/', re.I)
POST_PATHS = re.compile(r'/posts/|^/permalink\.php|^/story\.php|^/share/p/|^/share/[a-z0-9]+/?$|^/groups/[^/]+/permalink/', re.I)
PAGE_PHOTO = re.compile(r'^/[^/]+/photos/(?:(a\.\d+|pcb\.\d+)/)?(\d+)', re.I)

# the photo shown in the viewer: the largest picture on screen (or a video), and where the viewer is
VIEW_JS = r"""
var best = null, area = 0;
Array.from(document.images).forEach(function(i){
  var r = i.getBoundingClientRect(), a = r.width * r.height;
  if (i.naturalWidth > 200 && a > area && r.bottom > 0 && r.top < innerHeight) { best = i; area = a; }
});
var video = Array.from(document.querySelectorAll('video')).find(function(v){
  var r = v.getBoundingClientRect(); return r.width * r.height > area;
});
// the side panel (measured 14 Dec 2026): the page's name in the first heading, then the date, then the caption,
// then the comments (the second heading); nothing from the comments is read
// (a photo opened from a post shows in a dialog: its own panel, not the page's first)
var dialogs = document.querySelectorAll('div[role="dialog"]'), top = dialogs[dialogs.length - 1];
var side = (top && top.querySelector('[role="complementary"]')) || document.querySelector('div[role="complementary"]');
var author = '', when = '', caption = '';
if (side) {
  var heads = side.querySelectorAll('h2'), stop = heads[1] || null;
  author = heads[0] ? heads[0].innerText.replace(/\ufeff/g, '').trim() : '';
  var texts = Array.from(side.querySelectorAll('[dir="auto"]')).filter(function(e){
    // a link's words are not the caption ("This photo is from a post" links to the post)
    // only between the page's name and the comments: "This photo is from a post" stands above the name
    var after = !heads[0] || (heads[0].compareDocumentPosition(e) & Node.DOCUMENT_POSITION_FOLLOWING);
    return after && !(stop && (stop.compareDocumentPosition(e) & Node.DOCUMENT_POSITION_FOLLOWING)) && !e.closest('h2');
  }).map(function(e){ return [e.innerText.replace(/\ufeff/g, '').trim(), !!e.closest('a')]; });
  texts.forEach(function(pair){
    var t = pair[0];
    if (!t || t === author || /^[\d\s.,KkMm]+$/.test(t)) return;
    var first = t.split('\n')[0];
    if (!when && /\b(1[89]|20)\d\d\b|\d+\s*(h|min|j|d|ans?|years?|w|sem)\b/i.test(first) && first.length < 60) {
      when = (t.split('\n')[1] || first).trim(); if (when.length > 60) when = first; return;
    }
    if (!pair[1] && t.length > caption.length) caption = t;     // the date links to the post; a caption does not
  });
}
return {author: author, when: when, caption: caption.slice(0, 4000), page: location.href, src: best ? best.currentSrc || best.src : '', width: best ? best.naturalWidth : 0,
        height: best ? best.naturalHeight : 0, alt: best ? (best.alt || '') : '', video: !!video,
        title: document.title};
"""

# press the viewer's next (arguments[0] true) or previous button; false when it has none
STEP_JS = r"""
var words = arguments[0] ? /^(next photo|photo suivante|foto siguiente|nächstes foto|foto successiva|próxima foto|الصورة التالية|next)$/i
                         : /^(previous photo|photo précédente|foto anterior|vorheriges foto|foto precedente|الصورة السابقة|previous)$/i;
var b = Array.from(document.querySelectorAll('[aria-label]')).find(function(e){
  return words.test((e.getAttribute('aria-label') || '').trim()); });
if (!b) return false;
b.click(); return true;
"""

# the photo links of a post or an album page: [{href, text}] in the page's order
LINKS_JS = r"""
// a post's own address opens it as a dialog over the news feed (measured): read the dialog that holds photos
var dialogs = Array.from(document.querySelectorAll('div[role="dialog"]')).filter(function(d){
  return d.querySelector('a[href*="fbid="], a[href*="/photos/"]'); });
var root = dialogs[dialogs.length - 1] || document.querySelector('div[role="main"]') || document;
var seen = {}, out = [];
root.querySelectorAll('a[href*="fbid="], a[href*="/photos/"]').forEach(function(a){
  if (!a.querySelector('img') && !/^\+\d/.test((a.innerText || '').trim())) return;
  if (seen[a.href]) return; seen[a.href] = 1;
  out.push({href: a.href, text: (a.innerText || '').trim().slice(0, 20)});
});
return {links: out, title: document.title,
        text: words(root.querySelector('[data-ad-preview="message"], [data-ad-comet-preview="message"]')) || postText(root)};

// an element's words without Facebook's buttons in it ("See more", "See original", "Rate this translation")
function words(e) {
  if (!e) return '';
  var copy = e.cloneNode(true);
  copy.querySelectorAll('[role="button"]').forEach(function(b){ b.remove(); });
  copy.querySelectorAll('img[alt]').forEach(function(i){ i.replaceWith(i.alt); });
  return (copy.textContent || '').replace(/\s+/g, ' ').replace(/[\s·…]+$/, '').trim();
}

// a post without the message mark: its longest text that is not a link, above its first photo
function postText(root) {
  var photo = root.querySelector('a[href*="fbid="]'), best = '';
  Array.from(root.querySelectorAll('[dir="auto"]')).forEach(function(e){
    if (e.closest('a') || e.closest('h2,h3') || (photo && !(e.compareDocumentPosition(photo) & Node.DOCUMENT_POSITION_FOLLOWING))) return;
    var t = words(e);
    if (t.length > best.length) best = t;
  });
  return best;
}
"""


def on_facebook(url):
    host = (urlparse(url or '').hostname or '').lower()
    return any(host == h or host.endswith('.' + h) for h in HOSTS)


def kind(url):
    """'album' | 'photo' | 'post' for a Facebook address that may hold photos, else None (videos, reels,
    pages, other sites: read the usual way)."""
    if not on_facebook(url):
        return None
    parts = urlparse(url)
    path, query = parts.path or '/', parse_qs(parts.query)
    if VIDEO_PATHS.search(path) or path.startswith('/search/'):     # search/posts/ is a search, not a post
        return None
    if path.rstrip('/') == '/media/set' and query.get('set'):
        return 'album'
    if re.match(r'^/photo(\.php)?/?$', path) and query.get('fbid'):
        return 'photo'
    if PAGE_PHOTO.match(path):
        return 'photo'
    if POST_PATHS.search(path) or query.get('story_fbid') or re.match(r'^/\d{8,}/?$', path):   # /<post number>
        return 'post'
    return None


def set_of(url):
    """The set a photo address belongs to ('a.123' an album, 'pcb.456' a post's photos), or ''."""
    parts = urlparse(url or '')
    found = parse_qs(parts.query).get('set')
    if found:
        return found[0]
    match = PAGE_PHOTO.match(parts.path or '')
    return (match.group(1) or '') if match else ''


def fbid_of(url):
    parts = urlparse(url or '')
    found = parse_qs(parts.query).get('fbid')
    if found:
        return found[0]
    match = PAGE_PHOTO.match(parts.path or '')
    return match.group(2) if match else ''


def full_size(src):
    """(width, height) Facebook says the photo has at most ('cstp=mx2048x1363'), or None."""
    match = re.search(r'[?&]cstp=mx(\d+)x(\d+)', src or '')
    return (int(match.group(1)), int(match.group(2))) if match else None


def start_of(links, wanted_set=''):
    """The photo link the viewer is opened at: the first of the set wanted (a post's 'pcb.' set first when
    none is named), else the first photo link. None when the page links no photo."""
    photos = [link['href'] for link in links if fbid_of(link['href'])]
    if wanted_set:
        photos = [href for href in photos if set_of(href) == wanted_set] or photos
    post_sets = [href for href in photos if set_of(href).startswith('pcb.')]
    return (post_sets or photos or [None])[0]


def more_than_shown(links):
    """The '+16' of a post's last tile: how many photos it holds beyond those shown, else 0."""
    for link in links:
        match = re.match(r'^\+\s*(\d+)', link.get('text') or '')
        if match:
            return int(match.group(1))
    return 0


def clean_title(title):
    """'(2) NASA - National Aeronautics ... | Facebook' -> 'NASA - National Aeronautics ...'."""
    title = re.sub(r'^\(\d+\)\s*', '', title or '')
    return re.sub(r'\s*[|\-–]\s*Facebook\s*$', '', title).strip()
