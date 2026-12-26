"""What a page or a video says about itself: title, outlet, date, author, licence."""

import re

from cuttings.capture import headline as headlines
from cuttings.mcp_server import config, formatting, safety


# Publication details a page declares about itself: meta tags (Open Graph, article:, Dublin Core),
# the structured data news sites include (JSON-LD NewsArticle), and <time datetime>.
PAGE_META_JS = r"""
const meta = (...names) => { for (const n of names) { const el = document.querySelector(
  'meta[property="' + n + '"], meta[name="' + n + '"], meta[itemprop="' + n + '"]');
  if (el && el.content) return el.content.trim(); } return ''; };
let published = meta('article:published_time', 'og:published_time', 'datePublished', 'publish-date', 'pubdate',
                     'date', 'dc.date', 'DC.date.issued', 'sailthru.date', 'parsely-pub-date');
let author = meta('author', 'article:author', 'parsely-author', 'sailthru.author', 'dc.creator');
const walk = node => {
  if (!node || typeof node !== 'object') return;
  if (Array.isArray(node)) { node.forEach(walk); return; }
  if (!published && node.datePublished) published = String(node.datePublished);
  if (!author && node.author) {
    const a = Array.isArray(node.author) ? node.author[0] : node.author;
    author = typeof a === 'string' ? a : (a && a.name) || '';
  }
  if (!publisher && node.publisher) {
    const p = Array.isArray(node.publisher) ? node.publisher[0] : node.publisher;
    publisher = typeof p === 'string' ? p : (p && p.name) || '';
  }
  if (node['@graph']) walk(node['@graph']);
};
let publisher = '';
for (const script of document.querySelectorAll('script[type="application/ld+json"]')) {
  try { walk(JSON.parse(script.textContent)); } catch (e) {}
}
if (!published) { const t = document.querySelector('article time[datetime], time[datetime]');
                  if (t) published = t.getAttribute('datetime'); }
if (!author) {  // the byline on the page: a link to the author's page, or the byline's own text
  const el = document.querySelector('article [rel="author"], [itemprop="author"] [itemprop="name"], [rel="author"], ' +
    '[itemprop="author"], a[href*="/author/"], a[href*="/authors/"], a[href*="/profile/"], a[href*="/people/"], ' +
    '[class*="byline" i] a, [class*="byline" i]');
  if (el) author = (el.innerText || el.textContent || '').replace(/\s+/g, ' ').replace(/^(by|par|von|por|بقلم)\s+/i, '').trim().slice(0, 120);
}
const h1 = document.querySelector('main h1, article h1, h1');
return {published: published, author: author, site: meta('og:site_name') || publisher || meta('application-name'),
        publisher: publisher,
        title: meta('og:title', 'twitter:title') || document.title,
        headline: h1 && h1.innerText ? h1.innerText.replace(/\s+/g, ' ').trim() : ''};
"""


def page_text(browser, limit=100000):
    try:
        text = browser.execute_script('return document.body ? document.body.innerText : ""')
        return text[:limit] if isinstance(text, str) else ''
    except Exception:
        return ''


def page_meta(browser):
    """{'published': 'YYYY-MM-DD' or '', 'author', 'site', 'page_title'} of the open page."""
    try:
        found = browser.execute_script(PAGE_META_JS) or {}
    except Exception:
        found = {}
    if not isinstance(found, dict):
        found = {}
    date = re.match(r'(\d{4}-\d{2}-\d{2})', str(found.get('published') or ''))
    return {'published': date.group(1) if date else formatting.short(str(found.get('published') or ''), 40),
            'author': formatting.short(str(found.get('author') or ''), 120), 'site': formatting.short(str(found.get('site') or ''), 80),
            'publisher': formatting.short(str(found.get('publisher') or ''), 80),
            'page_title': formatting.short(str(found.get('title') or ''), config.MAX_TITLE_CHARS),
            'headline': formatting.short(str(found.get('headline') or ''), config.MAX_TITLE_CHARS)}


def _outlet(meta, url):
    """The outlet's name: the page's own (og:site_name, the publisher in its JSON-LD), else its address."""
    name = (meta or {}).get('site') or (meta or {}).get('publisher') or ''
    return name.strip() or safety.host_of(url)


def source_fields(meta, url):
    """What the editor needs for a small source tag on a capture: outlet, publication date, author, the tag
    itself ("Outlet \u00b7 24 Nov 2026"), and what could not be found ('missing')."""
    meta = meta or {}
    outlet = _outlet(meta, url)
    date = headlines.nice_date(meta.get('published')) if meta.get('published') else ''
    author = meta.get('author') or ''
    linked = author.startswith('http')
    if linked:      # the author's page ("https://www.latimes.com/people/ella-chakarian"): its name, if it says one
        author = author_from_address(author)
    fields = {'outlet': outlet, 'published': meta.get('published') or None, 'author': author or None,
              'source_tag': ' \u00b7 '.join(p for p in (outlet, date) if p)}
    missing = [name for name, value in (('date', date), ('author', author)) if not value]
    if missing:
        fields['missing'] = missing
    kept = dict((k, v) for k, v in fields.items() if v)
    if linked and not author:
        kept['author'] = None       # replaces the address in an entry made from the page's metadata
    return kept


def author_from_address(address):
    """'Ella Chakarian' from an author page's address ending in /people/ella-chakarian, or ''."""
    found = re.search(r'/(?:people|author|authors|by|staff|journalists?|profile|profiles|contributors?)/'
                      r'([a-z]+(?:-[a-z]+){1,3})/?(?:[?#].*)?$', address or '', re.I)
    return ' '.join(word.capitalize() for word in found.group(1).split('-')) if found else ''


def source_line(entry):
    return 'Source tag: %s (outlet %s; date %s; author %s)' % (
        entry.get('source_tag') or entry.get('outlet') or '?', entry.get('outlet') or 'not found',
        entry.get('published') or 'not found on the page', entry.get('author') or 'not found on the page')


def tidy_line(tidy):
    """What a clean crop left out, for the reply."""
    tidy = tidy or {}
    parts = []
    if tidy.get('hidden'):
        labels = sorted(set(tidy.get('labels') or []))
        parts.append('hid %d bits of page clutter in the crop%s' % (
            tidy['hidden'], ' (%s)' % ', '.join('"%s"' % formatting.short(l, 30) for l in labels[:4]) if labels else ''))
    if tidy.get('popup'):
        parts.append('a pop-up over the passage was hidden for the capture, not answered ("%s")'
                     % formatting.short(tidy['popup'], 60))
    if tidy.get('crossing'):
        parts.append('WARNING: %d line(s) still cross the edge of the crop - look at the picture' % tidy['crossing'])
    return ('\nClean crop: ' + '; '.join(parts)) if parts else ''


def video_meta(info):
    """Credits details from yt-dlp's information about a downloaded video."""
    info = info or {}
    date = str(info.get('upload_date') or '')
    return {'title': info.get('title') or info.get('fulltitle'),
            'channel': info.get('uploader') or info.get('channel') or info.get('creator'),
            'channel_url': info.get('uploader_url') or info.get('channel_url'),
            'channel_id': info.get('channel_id'), 'channel_home': info.get('channel_url'),
            'published': '%s-%s-%s' % (date[:4], date[4:6], date[6:8]) if re.match(r'^\d{8}$', date) else None,
            'duration_seconds': info.get('duration'), 'page': info.get('webpage_url'),
            'platform': info.get('extractor_key'), 'video_id': info.get('id'),
            'license': info.get('license'), 'best_resolution': _best_resolution(info)}


def _best_resolution(info):
    """The shorter side of the largest picture the video site offers (720 for 1280x720 or 720x1280)."""
    sizes = [min(f.get('width') or f.get('height') or 0, f.get('height') or 0)
             for f in (info or {}).get('formats') or [] if f.get('vcodec') not in (None, 'none') and f.get('height')]
    return max(sizes) if sizes else None
