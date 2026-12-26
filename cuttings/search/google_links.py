#  coding: utf-8
"""Google's result links (google.com/goto?url=...) and how to get the real address behind them.
Shared by NewsSearch and VideoSearch (short videos)."""

import re
import time

from cuttings.search.google_params import chrome_user_agent

from urllib.error import HTTPError
from urllib.parse import urljoin, urlparse
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

GOOGLE_HOST = re.compile(r'(^|\.)google\.[a-z]{2,3}(\.[a-z]{2})?$')


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def is_google_link(url):
    return bool(GOOGLE_HOST.search(urlparse(url or '').hostname or ''))


def resolve_link(link, proxy=None):
    """One request without following the redirect gives the real address, without downloading
    the page. Google answers some links with a page that redirects using JavaScript instead;
    those come back unchanged (see resolve_in_browser)."""
    handlers = [_NoRedirect()]
    if proxy:
        proxy_url = proxy if '://' in proxy else 'http://' + proxy
        handlers.append(ProxyHandler({'http': proxy_url, 'https': proxy_url}))
    try:
        request = Request(link, headers={"User-Agent": "Mozilla/5.0"})
        build_opener(*handlers).open(request, None, 10).close()
    except HTTPError as e:
        location = e.headers.get('Location') if e.code in (301, 302, 303, 307, 308) else None
        if location:
            return urljoin(link, location)
    except Exception:
        pass
    return link


def resolve_in_browser(browser, link, timeout=30):
    """Let Chrome follow a link that redirects with JavaScript, and stop loading as soon as the
    address leaves Google, so the page itself is not downloaded. Google's waiting page gets
    longer with each such link; that delay is waited out, not worked around."""
    from selenium.common.exceptions import TimeoutException
    deadline = time.time() + timeout
    try:
        # a short load timeout: only the address is needed, not the loaded page
        browser.set_page_load_timeout(2)
        try:
            browser.get(link)
        except TimeoutException:
            pass
        while time.time() < deadline:
            try:
                url = browser.current_url
            except TimeoutException:
                url = ''
            if url.startswith('http') and not is_google_link(url):
                browser.execute_script("window.stop();")
                return url
            time.sleep(0.3)
    except Exception:
        pass
    finally:
        try:
            browser.set_page_load_timeout(300)  # Selenium's default
        except Exception:
            pass
    return link


def resolve_all_in_browser(browser, items, silent=False, what='results', slow_after=20):
    """Resolve item['link'] for items whose link is still Google's, in Chrome. Stops when Google
    slows a link down by more than slow_after seconds and keeps Google's links for the rest."""
    unresolved = [item for item in items if is_google_link(item['link'])]
    if unresolved and not silent:
        print("Google only gives the address of %d %s after a waiting page that gets longer with "
              "each one; this can take a while..." % (len(unresolved), what))
    for number, item in enumerate(unresolved):
        started = time.time()
        item['link'] = resolve_in_browser(browser, item['google_link'])
        if time.time() - started > slow_after and number + 1 < len(unresolved):
            if not silent:
                print("Google is slowing these down; keeping the Google links for the other %d %s."
                      % (len(unresolved) - number - 1, what))
            break


WAITING_PAGE = re.compile(r'<meta[^>]+content="(\d+);\s*url=([^"]+)"', re.I)


def resolve_patiently(link, proxy=None, cancel=None, max_wait=60, opener=None, sleep=time.sleep):
    """The real address behind a Google link, without a browser. Google answers the first few links
    of a results page with a redirect; after that with a waiting page ("<meta refresh> N seconds") whose
    delay grows with each link. That delay is waited out, not worked around: the address is fetched
    again after N seconds. Returns (address, seconds waited); the Google link itself when Google asks
    to wait more than max_wait, or when cancel (a threading.Event) is set."""
    if opener is None:
        handlers = [_NoRedirect()]
        if proxy:
            proxy_url = proxy if '://' in proxy else 'http://' + proxy
            handlers.append(ProxyHandler({'http': proxy_url, 'https': proxy_url}))
        opener = build_opener(*handlers)
    waited, current = 0, link
    for _ in range(4):
        try:
            # the installed Chrome's own user agent, not a bare "Mozilla/5.0" (an obvious bot on Google)
            response = opener.open(Request(current, headers={"User-Agent": chrome_user_agent() or "Mozilla/5.0"}), None, 15)
            page = response.read(20000).decode('utf-8', 'replace')
            response.close()
        except HTTPError as e:
            location = e.headers.get('Location') if e.code in (301, 302, 303, 307, 308) else None
            if not location:
                return link, waited
            location = urljoin(current, location)
            if not is_google_link(location):
                return location, waited
            current = location
            continue
        except Exception:
            return link, waited
        found = WAITING_PAGE.search(page)
        if not found:
            return link, waited
        delay = int(found.group(1))
        if delay > max_wait:
            return link, waited
        if cancel is not None:
            if cancel.wait(delay):
                return link, waited
        else:
            sleep(delay)
        waited += delay
        current = urljoin(current, found.group(2).replace('&amp;', '&'))
    return link, waited


# The picture of a result card (a video's or an article's thumbnail), for scripts that read results: an
# address, or the picture itself as a data: address. Google draws some only when the card is on screen and
# lists their addresses in google.ldi (measured 1 Dec 2026); site logos and icons are not it.
CARD_PICTURE_JS = r"""
const cardPicture = card => {
  const lazy = (window.google && google.ldi) || {};
  for (const img of card.querySelectorAll('img')) {
    const src = img.getAttribute('src') || '';
    const width = img.width || Number(img.getAttribute('width')) || 0;
    if (/productlogos|\/branding\//.test(src) || (width && width < 60)) continue;
    if (img.id && lazy[img.id]) return lazy[img.id];
    if (/^https?:/.test(src)) return src;
    if (src.startsWith('data:image') && src.length > 400) return src;
  }
  return '';
};
"""


# Google's "Redirect Notice" (a link it will not follow by itself): the address it names, for a person to click
NOTICE_JS = r"""
(() => {
  const text = (document.body ? document.body.innerText : '').replace(/\s+/g, ' ').trim();
  const notice = /redirect notice|is (trying to )?send(ing)? you to|vous redirige|يحاول.*توجيهك/i.test(document.title + ' ' + text);
  const links = [...document.querySelectorAll('a[href^="http"]')].map(a => a.href)
      .filter(h => !/^https?:\/\/([^\/]+\.)?google\.[^\/]+\//.test(h));
  return {notice: notice, address: links.length === 1 ? links[0] : '', said: (document.title + ' - ' + text).slice(0, 200)};
})()
"""
