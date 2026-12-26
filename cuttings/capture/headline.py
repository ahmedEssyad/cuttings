"""Headline cards: an article's kicker, headline and byline, either cropped from the page itself (with ads,
navigation and banners hidden) or set as a neutral card with the page's own words, in light and dark."""

import datetime
import html

from cuttings.capture.clean_crops import CROP_HELPERS_JS

# Finds the article's headline (the visible h1-like element with the biggest type near the top, preferring
# one that matches og:title), then the kicker above it and the byline, date and standfirst near it. Marks
# them (data-cuttings-keep) and returns their text and the area around them, in page coordinates.
HEADLINE_JS = CROP_HELPERS_JS + r"""
const clean = t => (t || '').replace(/\s+/g, ' ').trim();
const fold = t => clean(t).toLowerCase().replace(/[^\p{L}\p{N}]+/gu, ' ').trim();
const visible = el => {
  if (!el) return false;
  const r = el.getBoundingClientRect();
  if (r.width < 2 || r.height < 2) return false;
  return !el.checkVisibility || el.checkVisibility({checkOpacity: true, checkVisibilityCSS: true});
};
// text of an element without its buttons, icons and share links
const textWithout = el => { let text = el.innerText || '';
  el.querySelectorAll('button, [class*="share" i], [aria-label*="share" i], [class*="social" i], ' +
    '[class*="follow" i], a[href*="twitter.com"], a[href*="x.com/"], a[href*="facebook.com"], a[href*="linkedin.com"]')
    .forEach(n => { const t = n.innerText || ''; if (t) text = text.replace(t, ' '); });
  return clean(text); };
const meta = (...names) => { for (const n of names) { const el = document.querySelector(
  'meta[property="' + n + '"], meta[name="' + n + '"]'); if (el && el.content) return el.content.trim(); } return ''; };
document.querySelectorAll('[data-cuttings-keep]').forEach(el => el.removeAttribute('data-cuttings-keep'));
window.scrollTo(0, 0);
const og = fold(meta('og:title', 'twitter:title'));
let headline = null, best = -1;
for (const el of document.querySelectorAll('h1, [itemprop="headline"], [data-testid*="headline" i], [class*="headline" i]')) {
  if (!visible(el)) continue;
  const text = clean(el.innerText);
  if (text.length < 12 || text.length > 320) continue;
  const top = el.getBoundingClientRect().top + scrollY;
  if (top > 2500) continue;
  let score = parseFloat(getComputedStyle(el).fontSize) || 0;
  if (el.tagName === 'H1') score += 20;
  if (el.closest('article, main, [role="main"]')) score += 10;
  if (og && (og.includes(fold(text).slice(0, 40)) || fold(text).includes(og.slice(0, 40)))) score += 30;
  if (score > best) { headline = el; best = score; }
}
if (!headline) return {found: false};
const h = headline.getBoundingClientRect();
const near = (selector, above, below, minLength, maxLength) => {
  let found = null, distance = 1e9;
  for (const el of document.querySelectorAll(selector)) {
    if (!visible(el) || el.contains(headline) || headline.contains(el)) continue;
    const text = clean(el.innerText);
    if (text.length < minLength || text.length > maxLength) continue;
    const r = el.getBoundingClientRect();
    if (r.top < h.top - above || r.top > h.bottom + below) continue;
    if (r.right < h.left - 400 || r.left > h.right + 400) continue;
    const d = r.top >= h.bottom ? r.top - h.bottom : (h.top - r.bottom) * 1.5;
    if (d < distance) { found = el; distance = d; }
  }
  return found;
};
// the author's name itself first (a link to their page), the byline box only when there is none
const byline = near('[rel="author"], [itemprop="author"], a[href*="/profile/"], a[href*="/author"], ' +
                    'a[href*="/people/"], a[href*="/journalists/"]', 300, 700, 3, 80) ||
               near('[class*="byline" i], [data-testid*="byline" i], [class*="author" i], address', 300, 700, 3, 160);
const date = near('time, [itemprop="datePublished"], [class*="timestamp" i], [class*="dateline" i], ' +
                  '[class*="publish" i], [class*="date" i]', 300, 700, 4, 80);
let kicker = near('[class*="kicker" i], [class*="eyebrow" i], [data-testid*="kicker" i], [class*="section" i] a, ' +
                  '[class*="label" i], [class*="tag" i]', 260, 0, 2, 60);  // above the headline only (checked next)
if (kicker && kicker.getBoundingClientRect().top >= h.top) kicker = null;
const dek = near('[class*="standfirst" i], [class*="dek" i], [class*="subhead" i], [class*="summary" i], ' +
                 '[data-testid*="standfirst" i], h2', 0, 300, 30, 420);
// a byline or date element is often one name or one link: use the whole line or block it is in
// (a step up may add a little - "and Graeme Wearden" - but not a whole block of dates and links)
// It stops at the page's own byline element, and grows to about 2.5 times the text it started with.
const grow = el => {
  if (!el) return el;
  const limit = clean(el.innerText).length * 2.5 + 10;
  let e = el;
  while (e.parentElement && !e.parentElement.contains(headline) && !e.matches('address, [class*="byline" i]') &&
         clean(e.parentElement.innerText).length <= limit) e = e.parentElement;
  return e;
};
const bylineBlock = grow(byline), dateBlock = grow(date);
const picked = [headline, kicker, dek, bylineBlock, dateBlock].filter(Boolean);
picked.forEach(el => el.setAttribute('data-cuttings-keep', '1'));
// the area: around the TEXT of the picked elements (their lines, not their boxes - a standfirst's box can
// span the page while its words stay in a column), so whole lines and whole words are inside
const textBox = el => { const lines = cuttingsLines(el).filter(l => !l.el.closest(cuttingsClutter) || l.el === el);
  if (!lines.length) { const r = el.getBoundingClientRect();
    return {left: r.left + scrollX, right: r.right + scrollX, top: r.top + scrollY, bottom: r.bottom + scrollY}; }
  return {left: Math.min(...lines.map(l => l.left)), right: Math.max(...lines.map(l => l.right)),
          top: Math.min(...lines.map(l => l.top)), bottom: Math.max(...lines.map(l => l.bottom))}; };
const hb = textBox(headline);
let left = hb.left, right = hb.right, top = hb.top, bottom = hb.bottom;
// nearest first; a part far from what is kept (a large picture between them, hidden as clutter, left an empty
// middle on anthropic.com) stays out of the crop: more than 2.5 of the headline's lines away (at least 160 px)
const lineHeight = parseFloat(getComputedStyle(headline).lineHeight) || parseFloat(getComputedStyle(headline).fontSize) * 1.2 || 40;
const gap = Math.max(160, lineHeight * 2.5);
const named = [['kicker', kicker], ['standfirst', dek], ['byline', bylineBlock], ['date', dateBlock]]
  .filter(p => p[1]).map(p => [p[0], p[1], textBox(p[1])]);
named.sort((a, b) => Math.max(a[2].top - hb.bottom, hb.top - a[2].bottom) - Math.max(b[2].top - hb.bottom, hb.top - b[2].bottom));
const apart = [];
for (const [name, el, r] of named) {
  if (r.top > bottom + gap || r.bottom < top - gap || r.bottom - top > 1400) {
    apart.push(name); el.removeAttribute('data-cuttings-keep'); continue; }
  top = Math.min(top, r.top); bottom = Math.max(bottom, r.bottom);
  left = Math.min(left, r.left); right = Math.max(right, r.right);
}
const pad = 24;
const background = el => { for (let e = el; e; e = e.parentElement) { const c = getComputedStyle(e).backgroundColor;
  if (c && c !== 'transparent' && !/rgba\(.*,\s*0\)$/.test(c)) return c; } return 'rgb(255, 255, 255)'; };
return {found: true, headline: clean(headline.innerText), kicker: kicker ? clean(kicker.innerText) : '',
        byline: bylineBlock ? textWithout(bylineBlock) : '', date: date ? clean(date.innerText) : '',
        datetime: date ? (date.getAttribute('datetime') || '') : '', dek: dek ? clean(dek.innerText) : '', apart: apart,
        lang: document.documentElement.lang || '', direction: getComputedStyle(headline).direction,
        background: background(headline),
        clip: {x: Math.max(0, left - pad), y: Math.max(0, top - pad),
               width: right - left + 2 * pad, height: bottom - top + 2 * pad}};
"""

# Hides what is not the header inside its area: ads, iframes, share and newsletter boxes - never an element
# holding the headline, kicker, byline or date. Fixed and sticky bars are hidden separately (mcp_server's
# _hide_overlays), which never hides a paywall or a bot check. Returns how many were hidden.
HIDE_CLUTTER_JS = r"""
const area = arguments[0];
const keep = Array.from(document.querySelectorAll('[data-cuttings-keep]'));
// an element holding a kept part or the author's details stays; things inside a kept part (share buttons
// in a byline) may go
const author = '[rel="author"], [itemprop="author"], [class*="author" i], address';
const holdsKept = el => keep.some(k => el.contains(k)) || el.matches(author) || !!el.querySelector(author);
// a list made only of links (related stories under a standfirst)
const linkList = el => el.matches('ul, ol') && el.children.length > 0 &&
  Array.from(el.children).every(li => li.querySelector('a') && clean(li.innerText) === clean(li.querySelector('a').innerText));
const clean = t => (t || '').replace(/\s+/g, ' ').trim();
const overlaps = r => !(r.right + scrollX < area.x || r.left + scrollX > area.x + area.width ||
                        r.bottom + scrollY < area.y || r.top + scrollY > area.y + area.height);
let hidden = 0;
const clutter = 'iframe, ins, [id*="google_ads" i], [class*="advert" i], [class*="ad-slot" i], [class*="ad-container" i], ' +
                '[data-ad], [data-ad-slot], [aria-label*="advert" i], [class*="share" i], [aria-label*="share" i], ' +
                '[class*="social" i], [class*="newsletter" i], [class*="related" i], [class*="video-player" i], ' +
                'nav, [role="navigation"], header[role="banner"], aside, [class*="rail" i], [class*="sidebar" i], ' +
                '[class*="standfirst" i] ul, [class*="standfirst" i] ol, [class*="dek" i] ul, ' +
                'figure, picture, video, img';
const pictures = 'figure, picture, video, img';
for (const el of document.querySelectorAll('body *')) {
  if (!el.matches(clutter) && !linkList(el)) continue;
  const style = getComputedStyle(el);
  if (style.position === 'fixed' || style.position === 'sticky') continue;
  if (holdsKept(el) || style.visibility === 'hidden') continue;
  const r = el.getBoundingClientRect();
  if (r.width < 1 || r.height < 1 || !overlaps(r)) continue;
  if (el.matches(pictures) && r.width < 200) continue;  // keep byline photos and small icons
  el.setAttribute('data-cuttings-hidden', el.style.visibility || '');
  el.style.visibility = 'hidden';
  hidden++;
}
return hidden;
"""

RESTORE_CLUTTER_JS = r"""
document.querySelectorAll('[data-cuttings-hidden]').forEach(el => {
  el.style.visibility = el.getAttribute('data-cuttings-hidden'); el.removeAttribute('data-cuttings-hidden'); });
document.querySelectorAll('[data-cuttings-keep]').forEach(el => el.removeAttribute('data-cuttings-keep'));
"""

# What is on top at the middle of the headline (a paywall or check laid over it would be).
HEADLINE_COVER_JS = r"""
const el = document.querySelector('[data-cuttings-keep]');
if (!el) return null;
el.scrollIntoView({block: 'center'});
const r = el.getBoundingClientRect();
const top = document.elementFromPoint(r.left + r.width / 2, r.top + Math.min(r.height / 2, 30));
if (!top || el.contains(top) || top.contains(el)) return null;
let cover = top;
for (let e = top; e; e = e.parentElement) {
  const p = getComputedStyle(e).position;
  if (p === 'fixed' || p === 'sticky' || p === 'absolute') cover = e;
}
return (cover.innerText || cover.getAttribute('aria-label') || '').replace(/\s+/g, ' ').slice(0, 300) || '(an element)';
"""


def luminance(css_colour):
    """0 (black) to 1 (white) for 'rgb(r, g, b)' / 'rgba(...)'."""
    import re
    values = [float(v) for v in re.findall(r'[\d.]+', css_colour or '')[:3]]
    if len(values) < 3:
        return 1.0
    r, g, b = (v / 255 for v in values)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def nice_date(value):
    """'24 Nov 2026' from an ISO date or date-time; other text as it is."""
    try:
        day = datetime.date.fromisoformat(str(value)[:10])
        return '%d %s' % (day.day, day.strftime('%b %Y'))
    except ValueError:
        return value or ''


def clean_byline(byline, date_text, author):
    """The byline as the page shows it (without the date when they share a line), or 'By <author>' from
    the page's metadata when there is no byline on the page."""
    text = (byline or '').replace(date_text or '\0', '')
    text = ' '.join(word for word in text.split() if not word.startswith('@')).strip(' |·,-–—')
    if not text and author and not author.startswith('http'):
        text = 'By ' + author
    return text[:160]


CARD_THEMES = {
    'light': {'background': '#ffffff', 'text': '#111111', 'muted': '#5f6368', 'rule': '#dadce0'},
    'dark': {'background': '#121212', 'text': '#f1f1f1', 'muted': '#a8a8a8', 'rule': '#3a3a3a'},
}


def card_html(site, date, headline, byline, host, theme='light', lang='', width=900):
    """A neutral card with the page's own words: kicker (site and date), headline, byline, address.
    Deliberately not the site's design (no logo or fonts): it cites the article, it does not imitate it."""
    colours = CARD_THEMES[theme]
    size = 40 if len(headline) > 120 else 46 if len(headline) > 80 else 54
    escape = html.escape
    # each part isolated: an Arabic site name beside a Latin date kept "22 Oct 2026" in order (was "OCT 2026 22")
    kicker = ' · '.join('<bdi>%s</bdi>' % escape(p) for p in (site, date) if p)
    return u"""<!doctype html><html lang="{lang}"><head><meta charset="utf-8"><style>
html, body {{ margin: 0; background: {background}; }}
#card {{ width: {width}px; box-sizing: border-box; padding: 56px 64px 44px; background: {background}; color: {text};
        font-family: -apple-system, "Segoe UI", Roboto, "Noto Sans", "Noto Sans Arabic", Arial, sans-serif; }}
.kicker {{ font-size: 19px; letter-spacing: 0.08em; text-transform: uppercase; color: {muted}; font-weight: 600; }}
h1 {{ font-family: Georgia, "Times New Roman", "Noto Serif", "Noto Naskh Arabic", serif; font-size: {size}px;
      line-height: 1.14; font-weight: 700; margin: 22px 0 0; }}
.byline {{ margin-top: 26px; font-size: 22px; color: {muted}; }}
.source {{ margin-top: 34px; padding-top: 16px; border-top: 1px solid {rule}; font-size: 17px; color: {muted}; }}
</style></head><body><div id="card" dir="auto">
<div class="kicker" dir="auto">{kicker}</div><h1 dir="auto">{headline}</h1>{byline_html}
<div class="source">{host}</div></div></body></html>""".format(
        lang=escape(lang or ''), width=width, size=size, kicker=kicker, headline=escape(headline),
        byline_html=('<div class="byline" dir="auto">%s</div>' % escape(byline)) if byline else '',
        host=escape(host), **colours)
