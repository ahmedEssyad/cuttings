"""JavaScript and selectors that find a post on a page (by words or by date)."""


# Marks the post (of those matching selector) that contains the words (folded: case, accents, quote
# marks and punctuation do not matter) and/or was posted on day: YYYY-MM-DD in a <time datetime> (as
# written or in local time), or the date written as text in a link or <time> ("19 Nov", "Nov 19, 2026";
# X shows dates that way to logged-out visitors). Returns true when one was found.
DAY_JS = r"""
const pad = n => String(n).padStart(2, '0');
const onDay = (el, day, forms) => Array.from(el.querySelectorAll('time, a')).some(t => {
  const value = t.getAttribute('datetime') || '';
  if (value) {
    if (value.startsWith(day)) return true;
    const d = new Date(value);
    if (!isNaN(d) && d.getFullYear() + '-' + pad(d.getMonth() + 1) + '-' + pad(d.getDate()) === day) return true;
  }
  const text = (t.innerText || '').replace(/\s+/g, ' ').trim();
  return text.length <= 40 && forms.some(f => text === f || text.includes(f + ',') || text.endsWith(f) && f.length > 8);
});
"""
FIND_POST_JS = DAY_JS + r"""
const selector = arguments[0], day = arguments[2], forms = arguments[3] || [];
const fold = t => (t || '').normalize('NFKD').replace(/[\u0300-\u036f]/g, '').toLowerCase()
  .replace(/[\u2018\u2019']/g, '').replace(/[^\p{L}\p{N}]+/gu, ' ').trim();
const wanted = fold(arguments[1]);
document.querySelectorAll('[data-cuttings-post]').forEach(e => e.removeAttribute('data-cuttings-post'));
for (const el of document.querySelectorAll(selector)) {
  const r = el.getBoundingClientRect();
  if (r.width < 50 || r.height < 30) continue;
  if (wanted && !fold(el.innerText).includes(wanted)) continue;
  if (day && !onDay(el, day, forms)) continue;
  el.setAttribute('data-cuttings-post', '1');
  return true;
}
return false;
"""
# Links to the own pages of posts that are cut short ("Show more"), from that day when one is given:
# their full text is only on the post's page.
SHORTENED_POSTS_JS = DAY_JS + r"""
const selector = arguments[0], day = arguments[1], forms = arguments[2] || [], links = [];
for (const el of document.querySelectorAll(selector)) {
  const more = Array.from(el.querySelectorAll('button, a, span, [data-testid*="show-more" i]'))
    .some(x => /^(show more|see more|more|\u2026\s*more)$/i.test((x.innerText || '').trim()) ||
               /show-more/i.test(x.getAttribute('data-testid') || ''));
  if (!more || (day && !onDay(el, day, forms))) continue;
  const own = Array.from(el.querySelectorAll('a[href]')).find(a => /\/(status|posts|p|comments)\/[\w-]+/.test(a.pathname) &&
                                                               a.host === location.host);
  if (own && !links.includes(own.href)) links.push(own.href);
}
return links.slice(0, 5);
"""
MAX_POST_SCROLLS = 30
# Where the post is on each site's post page (first visible match). Sites change their
# pages now and then; --selector overrides these.
POST_SELECTORS = [
    # logged in, posts are article[data-testid="tweet"]; logged out they are plain <article> elements
    (r'(^|\.)(x|twitter)\.com$', 'article[data-testid="tweet"], article'),
    (r'(^|\.)facebook\.com$', 'div[role="dialog"] div[role="article"], div[role="article"], div[data-pagelet^="FeedUnit"]'),
    (r'(^|\.)instagram\.com$', 'main article, article'),
    (r'(^|\.)reddit\.com$', 'shreddit-post, [data-testid="post-container"]'),
    (r'(^|\.)linkedin\.com$', '.feed-shared-update-v2, article'),
    (r'(^|\.)threads\.(net|com)$', 'div[data-pressable-container="true"]'),
    (r'(^|\.)bsky\.app$', '[data-testid^="postThreadItem-by-"]'),
    (r'(^|\.)mastodon\.|(^|\.)mstdn\.', '.detailed-status'),
    (r'(^|\.)tiktok\.com$', '[data-e2e="browse-video"], [class*="DivVideoDetailContainer"]'),
]
LOGIN_HINT = ("the site may only show it to logged-in visitors: run once with --show_browser "
              "--chrome_profile <folder>, log in in that window, then keep using that --chrome_profile")


# Fixed and sticky layers that are not the post nor inside it (X's "Log in or sign up ... Continue" column, its
# "Post" header, "Scan to get the app"): drawn over a long post's lower lines in its capture. Hidden for the capture
# only (visibility, nothing removed); never a layer that holds the post.
HIDE_LAYERS_JS = r"""
const post = document.querySelector(arguments[0]);
let hidden = 0;
if (post) document.querySelectorAll('body *').forEach(el => {
  const position = getComputedStyle(el).position;
  if ((position !== 'fixed' && position !== 'sticky') || el.contains(post) || post.contains(el)) return;
  if (el.closest('[data-cuttings-layer]')) return;
  el.setAttribute('data-cuttings-layer', el.style.visibility || '');
  el.style.visibility = 'hidden';
  hidden += 1;
});
return hidden;
"""
SHOW_LAYERS_JS = r"""
document.querySelectorAll('[data-cuttings-layer]').forEach(el => {
  el.style.visibility = el.getAttribute('data-cuttings-layer'); el.removeAttribute('data-cuttings-layer'); });
"""

