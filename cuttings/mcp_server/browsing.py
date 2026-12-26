"""Opening pages in the session browser and reading what came back."""

import json

from mcp.server.mcpserver.exceptions import ToolError

from cuttings.capture import blocking
from cuttings.mcp_server import failures, formatting, links, refused_sites, safety, state
from cuttings.search import google_links
from cuttings.search.images.settings import DEFAULT_USER_AGENT
from cuttings.search.news.client import NewsSearch


def capture_hint():
    from cuttings.capture.posts.scripts import LOGIN_HINT
    return LOGIN_HINT


# ------------------------------------------------------------------ looking at things
def open_page(url, again=False):
    """Open url (or a Google redirect) in the session browser; returns the final address, which is
    checked too: a public page can redirect to a local or private one. A pop-up alert from the page is
    dismissed and the page tried once more. A site that refused the tool before (refused_sites) is skipped,
    unless again."""
    safety.check_url(url)
    if google_links.is_google_link(url):
        # the page browser never opens Google itself: the lane looks the address up first
        real, why = links.looked_up(url, tool='open page')
        if why:
            raise ToolError('Could not open %s: where this Google link goes could not be looked up now (%s).' % (url, why))
        url = real
    found = None if again else refused_sites.known(url)
    if found:
        raise ToolError(refused_sites.skipped(found))
    news = NewsSearch()
    for attempt in (1, 2):
        try:
            news.open_article(state.session.get_browser(url), url, 30)
            break
        except Exception as e:
            alert = type(e).__name__ == 'UnexpectedAlertPresentException' or 'Alert Text' in str(e)
            if alert and attempt == 1:
                try:
                    state.session.browser.switch_to.alert.dismiss()
                except Exception:
                    pass
                continue
            raise ToolError('Could not open %s: %s.' % (url, failures.plain_error(e)))
    return state.session.check_landing()


# the panels of consent tools (OneTrust, Didomi, Quantcast, Cookiebot, TrustArc, Usercentrics, Sourcepoint, Funding
# Choices...): their whole cookie notice sits in the page, often hidden, and is longer than many articles (CNBC's
# 1,400 words came back as the article)
CONSENT_PANELS = ('#onetrust-consent-sdk, #onetrust-banner-sdk, #onetrust-pc-sdk, #didomi-host, .qc-cmp2-container, '
                  '#CybotCookiebotDialog, #truste-consent-track, #consent_blackbar, .truste_overlay, #usercentrics-root, '
                  '[id^="sp_message_container"], .fc-consent-root, #cmpbox, #cmpwrapper, .cmp-container, '
                  '[id*="cookie-consent" i], [class*="cookie-consent" i], [id*="cookie-notice" i], [class*="cookie-banner" i]')
ARTICLE_HTML_JS = """
const copy = document.documentElement.cloneNode(true);
copy.querySelectorAll(arguments[0]).forEach(e => e.remove());
return '<!DOCTYPE html>' + copy.outerHTML;
"""


def article_html(browser):
    """The page's HTML without the consent tools' panels (the copy only: the page itself is not changed)."""
    try:
        return browser.execute_script(ARTICLE_HTML_JS, CONSENT_PANELS) or browser.page_source
    except Exception:
        return browser.page_source


LINKS_JS = r"""
const seen = new Set(), out = [];
for (const a of document.querySelectorAll('a[href]')) {
  const text = (a.innerText || '').replace(/\s+/g, ' ').trim(), href = a.href.split('#')[0];
  if (!text || text.length < 3 || !/^https?:/.test(href) || seen.has(href)) continue;
  seen.add(href); out.push([text.slice(0, 90), href]);
}
return out.slice(0, 200);
"""
MENU_WORDS, MENU_LINE = 250, 4      # a page this short whose lines are this short is menus, not an article


def menu_like(text):
    """True when extracted text is a page's menus or a list of titles (short lines, few words), not an article."""
    lines = [line.split() for line in (text or '').split('\n') if line.strip()]
    if not lines or sum(len(line) for line in lines) >= MENU_WORDS:
        return False
    return sorted(len(line) for line in lines)[len(lines) // 2] <= MENU_LINE


def page_links(browser, url, most=40):
    """[(text, address)] of the page's links, its own site's first ('' when unreadable)."""
    try:
        found = browser.execute_script(LINKS_JS) or []
    except Exception:
        return []
    host = safety.host_of(url)
    return sorted(found, key=lambda link: safety.host_of(link[1]) != host)[:most]


def article_status(headline, text, page_paywall=False):
    """('ok' | 'paywall' | 'consent' | 'partial' | 'suspect', explanation) for text extracted as an article.
    page_paywall: the page around the article shows a subscription or login prompt."""
    headline_words = formatting.words(headline)
    overlap = (len(headline_words & formatting.words(text)) / float(len(headline_words))) if len(headline_words) >= 3 else None
    paywall = blocking.paywall_reason(text)
    if paywall and len(text.split()) < 400:
        return 'paywall', paywall
    if blocking.is_consent_text(text) and (overlap is None or overlap < 0.3):
        return 'consent', 'the page shows a cookie consent notice instead of the article'
    if page_paywall and len(text.split()) < 600:
        return 'partial', ('the page shows a subscription or login prompt: this may be only the beginning of the '
                           'article (if the user has a subscription, they can log in with browser(action="show"))')
    if overlap is not None and overlap < 0.2:
        return 'suspect', ('the text hardly mentions the words of the headline: it may not be the article - '
                           'check it (screenshot shows the page) before using it')
    return 'ok', ''


def fetch_json(url, limit=5 * 1024 * 1024):
    try:
        return json.loads(state.session.images.open_url(url, DEFAULT_USER_AGENT, 20).read(limit).decode('utf-8', 'replace'))
    except ValueError:
        raise ToolError('The price service sent something unreadable; try again later.')
