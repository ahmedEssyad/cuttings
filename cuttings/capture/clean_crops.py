"""Clean crops: lines of text in page coordinates, clutter hidden inside the crop only."""


# ------------------------------------------------------------------ clean crops of article text
# JS helpers shared by the quote and headline crops: the visible text lines of the page (one box per line of
# each text node, in page coordinates), what counts as clutter, and the labels that are clutter by their words.
CROP_HELPERS_JS = r"""
const cuttingsClutter = 'iframe, ins, [id*="google_ads" i], [class*="advert" i], [class*="ad-slot" i], ' +
  '[class*="ad-container" i], [class*="adunit" i], [class*="ad-unit" i], [data-ad], [data-ad-slot], ' +
  '[aria-label*="advert" i], [class*="sponsor" i], [class*="share" i], [aria-label*="share" i], ' +
  '[class*="social" i], [class*="newsletter" i], [class*="related" i], [class*="read-more" i], ' +
  '[class*="readmore" i], [class*="recommend" i], [class*="promo" i], [class*="outbrain" i], [class*="taboola" i], ' +
  'nav, [role="navigation"], [role="menu"], [role="menubar"], [class*="menu" i], [class*="breadcrumb" i], ' +
  '[class*="cookie" i], [id*="cookie" i], [class*="consent" i], [id*="consent" i], [class*="gdpr" i], ' +
  '[aria-label*="cookie" i], button, [role="button"], [class*="toolbar" i], [class*="actions" i]';
const cuttingsLabel = /^(advertisement|advertisements|advert|ad|ads|sponsored( content)?|paid (content|post)|promoted|story continues below( advertisement)?|article continues below( advertisement)?|continue reading( below)?|read more|related( articles| stories)?|recommended( for you)?|share( this( article| story)?)?|listen( to this article)?|save|print|comments?|publicit[ée]|annonce|anzeige|werbung|publicidad|anuncio|pubblicit[àa]|إعلان|اعلان|مقالات ذات صلة)$/i;
const cuttingsClean = t => (t || '').replace(/\s+/g, ' ').trim();
const cuttingsVisible = el => !!el && (el.checkVisibility ? el.checkVisibility({checkOpacity: true, checkVisibilityCSS: true})
  : getComputedStyle(el).visibility !== 'hidden');
const cuttingsIsLabel = el => { const t = cuttingsClean(el.innerText); return t.length > 0 && t.length < 50 && cuttingsLabel.test(t); };
const cuttingsLines = root => {
  const out = [], range = document.createRange();
  const walker = document.createTreeWalker(root || document.body, NodeFilter.SHOW_TEXT, {acceptNode: n => {
    const el = n.parentElement;
    if (!el || /^(SCRIPT|STYLE|NOSCRIPT|TEMPLATE)$/.test(el.tagName) || !n.nodeValue.trim())
      return NodeFilter.FILTER_REJECT;
    return cuttingsVisible(el) ? NodeFilter.FILTER_ACCEPT : NodeFilter.FILTER_REJECT; }});
  for (let n = walker.nextNode(); n; n = walker.nextNode()) {
    range.selectNodeContents(n);
    for (const r of range.getClientRects()) if (r.width > 1 && r.height > 1)
      out.push({left: r.left + scrollX, right: r.right + scrollX, top: r.top + scrollY, bottom: r.bottom + scrollY,
                el: n.parentElement});
  }
  return out;
};
"""
# Makes a crop clean before it is captured. arguments[0]: the area (page coordinates). Inside it, clutter
# (ads and their "Advertisement" labels, share buttons, menus, cookie text, "Read more") is hidden - never an
# element holding a kept part ([data-cuttings-keep]) or the highlighted passage, and never a fixed or sticky
# element (those are handled separately, and a paywall is never hidden). Then the crop is snapped to whole
# lines: a line of a kept part that crosses an edge grows the crop to hold it; any other line or picture
# crossing an edge is hidden, so no cut words or half glyphs show at the edges.
# Returns {area, hidden: count, labels: [their words], crossing: lines still crossing an edge}.
TIDY_CROP_JS = CROP_HELPERS_JS + r"""
let area = Object.assign({}, arguments[0]);
const keep = Array.from(document.querySelectorAll('[data-cuttings-keep]'));
const quote = window.__cuttingsQuote ? window.__cuttingsQuote.range : null;
const holdsKept = el => keep.some(k => el.contains(k)) ||
  (quote && el.contains(quote.commonAncestorContainer)) ||
  (quote && quote.intersectsNode && quote.intersectsNode(el) && !el.matches(cuttingsClutter));
const inKept = el => keep.some(k => k.contains(el)) || (quote && quote.intersectsNode && quote.intersectsNode(el));
const fixed = el => { for (let e = el; e && e !== document.body; e = e.parentElement) {
  const p = getComputedStyle(e).position; if (p === 'fixed' || p === 'sticky') return true; } return false; };
const box = el => { const r = el.getBoundingClientRect();
  return {left: r.left + scrollX, right: r.right + scrollX, top: r.top + scrollY, bottom: r.bottom + scrollY}; };
const meets = r => !(r.right <= area.x || r.left >= area.x + area.width || r.bottom <= area.y || r.top >= area.y + area.height);
const inside = r => r.left >= area.x - 0.5 && r.right <= area.x + area.width + 0.5 &&
                    r.top >= area.y - 0.5 && r.bottom <= area.y + area.height + 0.5;
let hidden = 0; const labels = [];
const hide = el => { if (el.hasAttribute('data-cuttings-hidden')) return;
  el.setAttribute('data-cuttings-hidden', el.style.visibility || ''); el.style.visibility = 'hidden'; hidden++; };
for (const el of document.querySelectorAll('body *')) {
  if (el.hasAttribute('data-cuttings-hidden') || !cuttingsVisible(el)) continue;
  const label = !el.children.length || el.children.length <= 2 ? cuttingsIsLabel(el) : false;
  if (!label && !el.matches(cuttingsClutter)) continue;
  if (holdsKept(el) || fixed(el)) continue;
  const r = box(el);
  if (r.right - r.left < 1 || r.bottom - r.top < 1 || !meets(r)) continue;
  if (label) labels.push(cuttingsClean(el.innerText));
  hide(el);
}
let crossing = 0;
for (let round = 0; round < 3; round++) {
  crossing = 0; let grown = false;
  for (const line of cuttingsLines(document.body)) {
    if (!meets(line) || inside(line) || line.el.closest('[data-cuttings-hidden]') || fixed(line.el)) continue;
    if (inKept(line.el)) {
      const left = Math.min(area.x, line.left - 4), top = Math.min(area.y, line.top - 4);
      const right = Math.max(area.x + area.width, line.right + 4), bottom = Math.max(area.y + area.height, line.bottom + 4);
      if (right - left - area.width < 700 && bottom - top - area.height < 300) {
        area = {x: left, y: top, width: right - left, height: bottom - top}; grown = true; continue;
      }
      crossing++; continue;
    }
    let el = line.el;
    while (el.parentElement && el.parentElement !== document.body && !holdsKept(el.parentElement) &&
           cuttingsClean(el.parentElement.innerText) === cuttingsClean(el.innerText)) el = el.parentElement;
    if (holdsKept(el)) { crossing++; continue; }
    hide(el);
  }
  for (const el of document.querySelectorAll('img, picture, video, svg, canvas, iframe, figure')) {
    if (el.closest('[data-cuttings-hidden]') || !cuttingsVisible(el) || holdsKept(el) || inKept(el) || fixed(el)) continue;
    const r = box(el);
    if (r.right - r.left < 8 || r.bottom - r.top < 8 || !meets(r) || inside(r)) continue;
    hide(el);
  }
  if (!grown) break;
}
area.x = Math.max(0, area.x); area.y = Math.max(0, area.y);
return {area: area, hidden: hidden, labels: labels.slice(0, 8), crossing: crossing};
"""
# Puts back what TIDY_CROP_JS (and headline.HIDE_CLUTTER_JS) hid.
RESTORE_TIDY_JS = r"""
document.querySelectorAll('[data-cuttings-hidden]').forEach(el => {
  el.style.visibility = el.getAttribute('data-cuttings-hidden'); el.removeAttribute('data-cuttings-hidden'); });
"""


def tidy_crop(browser, area):
    """Hide clutter inside area and snap it to whole lines (TIDY_CROP_JS). Returns (area, report dict)."""
    try:
        found = browser.execute_script(TIDY_CROP_JS, area) or {}
    except Exception:
        return area, {}
    return found.get('area') or area, found
