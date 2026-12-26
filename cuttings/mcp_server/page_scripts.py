"""JavaScript run in pages: finding and measuring a quote, hiding fixed bars."""

import time as _time

from cuttings.capture import blocking, clean_crops


# ------------------------------------------------------------------ quotes and frames
# Finds a passage on the page: text is folded so that quote marks, dashes, soft hyphens, zero-width
# characters, ellipses and capitals do not matter, and spacing is ignored altogether (sites write
# "17 %" with a thin space, or no space where the quote has one); inline elements (links, spans around
# numbers) do not split it. Only visible text counts (checkVisibility also looks at ancestors),
# and the first occurrence with a size on the page is used. It is highlighted with the CSS Custom
# Highlight API (the page itself is not changed) and kept in window.__cuttingsQuote for MEASURE_QUOTE_JS.
FIND_QUOTE_JS = r"""
const quote = arguments[0];
const FOLD = {'‘': "'", '’': "'", '‚': "'", '‛': "'", '′': "'", '´': "'", '`': "'",
              '“': '"', '”': '"', '„': '"', '″': '"', '«': '"', '»': '"',
              '‐': '-', '‑': '-', '‒': '-', '–': '-', '—': '-', '―': '-', '−': '-',
              ' ': ' ', ' ': ' ', ' ': ' ', ' ': ' ', ' ': ' ', ' ': ' ', ' ': ' ',
              ' ': ' ', ' ': ' ', ' ': ' ', ' ': ' ', ' ': ' ', '　': ' ',
              '­': '', '​': '', '‌': '', '‍': '', '⁠': '', '﻿': '', '…': '...'};
const fold = c => (Object.prototype.hasOwnProperty.call(FOLD, c) ? FOLD[c] : c).toLowerCase();
const isSpace = ch => /\s/.test(ch);
let wanted = '';
for (const c of quote) for (const f of fold(c)) if (!isSpace(f)) wanted += f;
if (!wanted) return null;
const visible = el => el.checkVisibility ? el.checkVisibility({visibilityProperty: true})
  : (getComputedStyle(el).visibility !== 'hidden' && getComputedStyle(el).display !== 'none');
const map = []; let text = '';
const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT, {acceptNode: node => {
  const el = node.parentElement;
  if (!el || /^(SCRIPT|STYLE|NOSCRIPT|TEMPLATE)$/.test(el.tagName)) return NodeFilter.FILTER_REJECT;
  return visible(el) ? NodeFilter.FILTER_ACCEPT : NodeFilter.FILTER_REJECT;
}});
while (walker.nextNode()) {
  const node = walker.currentNode, value = node.nodeValue;
  for (let i = 0; i < value.length; i++) for (const f of fold(value[i])) {
    if (!isSpace(f)) { text += f; map.push([node, i]); }
  }
}
let found = null, count = 0;
for (let at = text.indexOf(wanted); at >= 0; at = text.indexOf(wanted, at + 1)) {
  count++;
  const range = document.createRange();
  range.setStart(map[at][0], map[at][1]);
  const last = map[at + wanted.length - 1];
  range.setEnd(last[0], last[1] + 1);
  const r = range.getBoundingClientRect();
  if (r.width > 0 && r.height > 0) { found = range; break; }
}
if (!found) return {found: false, count: count};
if (window.CSS && CSS.highlights && window.Highlight) {
  CSS.highlights.set('cuttings-quote', new Highlight(found));
  if (!document.getElementById('cuttings-quote-style')) {
    const style = document.createElement('style');
    style.id = 'cuttings-quote-style';
    style.textContent = '::highlight(cuttings-quote) { background-color: #ffe066; color: inherit; }';
    document.head.appendChild(style);
  }
}
let block = found.commonAncestorContainer;
if (block.nodeType !== 1) block = block.parentElement;
while (block.parentElement && block.getBoundingClientRect().width < 300) block = block.parentElement;
block.scrollIntoView({block: 'center'});
window.__cuttingsQuote = {range: found, block: block};
return {found: true, count: count};
"""
# The text a person sees in an element, also when it is drawn inside a shadow root (innerText is empty there).
SHADOW_TEXT_JS = r"""
const cuttingsShownText = el => (el.innerText || '').trim() || (el.shadowRoot ? Array.from(el.shadowRoot.children)
  .filter(c => c.tagName !== 'STYLE').map(c => c.innerText || '').join(' ').trim() : '');
"""
# Where the highlighted passage is now (the area to capture, with some context), and whether something
# else is on top of it there: a bot wall, a paywall or a pop-up covering the article.
MEASURE_QUOTE_JS = clean_crops.CROP_HELPERS_JS + SHADOW_TEXT_JS + r"""
const context = arguments[0], q = window.__cuttingsQuote;
if (!q) return null;
let covered = null;
for (const rect of Array.from(q.range.getClientRects()).slice(0, 6)) {
  const x = rect.left + rect.width / 2, y = rect.top + rect.height / 2;
  if (x < 0 || y < 0 || x > window.innerWidth || y > window.innerHeight) continue;
  const el = document.elementFromPoint(x, y);
  if (el && !q.block.contains(el) && !el.contains(q.block)) {
    let cover = el;
    while (cover.parentElement && cover.parentElement !== document.body && cuttingsShownText(cover).length < 40)
      cover = cover.parentElement;
    covered = (cuttingsShownText(cover) || cuttingsShownText(el) || el.tagName.toLowerCase()).replace(/\s+/g, ' ').slice(0, 300);
    break;
  }
}
// whole lines only: the passage's own lines, then the lines of the same column around it (up to `context`
// pixels above and below, stopping at a gap such as an ad or a picture), never clutter or a fixed bar
const page = r => ({left: r.left + scrollX, right: r.right + scrollX, top: r.top + scrollY, bottom: r.bottom + scrollY});
const own = Array.from(q.range.getClientRects()).filter(r => r.width > 1 && r.height > 1).map(page);
if (!own.length) return null;
const b = page(q.block.getBoundingClientRect());
const qTop = Math.min(...own.map(r => r.top)), qBottom = Math.max(...own.map(r => r.bottom));
const heights = own.map(r => r.bottom - r.top).sort((a, c) => a - c), lh = heights[heights.length >> 1] || 20;
const fixed = el => { for (let e = el; e && e !== document.body; e = e.parentElement) {
  const p = getComputedStyle(e).position; if (p === 'fixed' || p === 'sticky') return true; } return false; };
const root = q.block.closest('article, main, [role="main"]') || q.block.parentElement || document.body;
const column = cuttingsLines(root).filter(l => l.right > b.left + 4 && l.left < b.right - 4 &&
  !l.el.closest(cuttingsClutter) && !cuttingsIsLabel(l.el) && !fixed(l.el));
const same = l => l.bottom > qTop + 1 && l.top < qBottom - 1;  // on the passage's own lines
let top = qTop, bottom = qBottom;
const above = column.filter(l => !same(l) && l.bottom <= qTop + 1 && l.top >= qTop - context - 1)
  .sort((a, c) => c.top - a.top);
for (const l of above) { if (top - l.bottom > lh * 1.6) break; top = Math.min(top, l.top); }
const below = column.filter(l => !same(l) && l.top >= qBottom - 1 && l.bottom <= qBottom + context + 1)
  .sort((a, c) => a.top - c.top);
for (const l of below) { if (l.top - bottom > lh * 1.6) break; bottom = Math.max(bottom, l.bottom); }
const picked = column.filter(l => l.top >= top - 1 && l.bottom <= bottom + 1).concat(own);
let left = Math.min(...picked.map(l => l.left)), right = Math.max(...picked.map(l => l.right));
// padding: a little, but never reaching the next line of text (no half lines at the edges)
const nextAbove = column.filter(l => l.bottom <= top + 1 && !picked.includes(l)).reduce((m, l) => Math.max(m, l.bottom), -1e9);
const nextBelow = column.filter(l => l.top >= bottom - 1 && !picked.includes(l)).reduce((m, l) => Math.min(m, l.top), 1e9);
const padTop = Math.max(2, Math.min(14, (top - nextAbove) / 2)), padBottom = Math.max(2, Math.min(14, (nextBelow - bottom) / 2));
const x = Math.max(0, left - 14);
right = Math.min(right + 14, document.documentElement.scrollWidth);
const y = Math.max(0, top - padTop);
return {x: x, y: y, width: right - x, height: bottom + padBottom - y, covered: covered};
"""
# Fixed and sticky elements (support banners, sticky headers, newsletter pop-ups, the fade above them)
# that are not part of the passage: listed with their text, so that paywalls and bot walls are never
# hidden (that would get around them), and hidden only during the capture.
LIST_OVERLAYS_JS = SHADOW_TEXT_JS + r"""
const block = window.__cuttingsQuote ? window.__cuttingsQuote.block : null, found = [];
// numbers never used before on this page: a second listing must not meet the first one's marks
const base = window.__cuttingsOverlays || 0;
// a pop-up drawn inside a shadow root (LA Times' terms notice): its host is static and empty, the layer
// inside it is fixed - the host stands for it
const shadowLayer = el => el.shadowRoot && Array.from(el.shadowRoot.querySelectorAll('*')).some(c => {
  const s = getComputedStyle(c), r = c.getBoundingClientRect();
  return (s.position === 'fixed' || s.position === 'sticky') && r.width > 1 && r.height > 1 && s.visibility !== 'hidden'; });
document.querySelectorAll('body *').forEach(el => {
  if (el.hasAttribute('data-cuttings-overlay')) return;
  const position = getComputedStyle(el).position;
  const layer = position !== 'fixed' && position !== 'sticky' && shadowLayer(el);
  if (position !== 'fixed' && position !== 'sticky' && !layer) return;
  if (block && (el.contains(block) || block.contains(el))) return;
  if (el.querySelector('[data-cuttings-keep]') || el.closest('[data-cuttings-keep]')) return;  // a headline card's parts
  const r = el.getBoundingClientRect();
  if ((!layer && (r.width < 1 || r.height < 1)) || getComputedStyle(el).visibility === 'hidden') return;
  found.push({index: base + found.length, text: cuttingsShownText(el).replace(/\s+/g, ' ').slice(0, 300)});
  el.setAttribute('data-cuttings-overlay', String(base + found.length - 1));
});
window.__cuttingsOverlays = base + found.length;
return found;
"""
HIDE_OVERLAYS_JS = r"""
for (const index of arguments[0]) {
  const el = document.querySelector('[data-cuttings-overlay="' + index + '"]');
  if (el) { el.setAttribute('data-cuttings-visibility', el.style.visibility || ''); el.style.visibility = 'hidden'; }
}
"""
RESTORE_OVERLAYS_JS = r"""
document.querySelectorAll('[data-cuttings-overlay]').forEach(el => {
  if (el.hasAttribute('data-cuttings-visibility')) { el.style.visibility = el.getAttribute('data-cuttings-visibility');
                                                 el.removeAttribute('data-cuttings-visibility'); }
  el.removeAttribute('data-cuttings-overlay');
});
"""


def hide_overlays(browser):
    """Hide fixed/sticky banners for a capture; never paywalls or bot checks. Returns the hidden count."""
    overlays = browser.execute_script(LIST_OVERLAYS_JS) or []
    hide = [o['index'] for o in overlays
            if not (blocking.paywall_reason(o.get('text')) or blocking.blocked_reason('', o.get('text') or ''))]
    if hide:
        browser.execute_script(HIDE_OVERLAYS_JS, hide)
        _time.sleep(0.3)
    return len(hide)
