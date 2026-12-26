"""Cookies for videos that refuse anonymous downloads: YouTube's from the tool's own Chrome, X's and
Facebook's from their signed-in browser (accounts_browsers) - never from the user's everyday browser."""

import os
import tempfile
import time as _time
from urllib.parse import urlparse

from cuttings.browser import accounts
from cuttings.mcp_server import accounts_browsers, config, state


COOKIE_DOMAINS = ('youtube.com', 'google.com', 'youtube-nocookie.com')


def is_youtube(url):
    host = urlparse(url or '').netloc.lower().split(':')[0]
    return host == 'youtu.be' or host == 'youtube.com' or host.endswith('.youtube.com')


def _cookie_wanted(domain):
    domain = (domain or '').lstrip('.').lower()
    return any(domain == d or domain.endswith('.' + d) for d in COOKIE_DOMAINS)


def netscape_cookies(cookies):
    """Chrome's cookies (CDP format) as a Netscape cookies file, the format yt-dlp reads."""
    lines = ['# Netscape HTTP Cookie File']
    for c in cookies:
        domain = c.get('domain') or ''
        if not domain or '\t' in (c.get('name', '') + c.get('value', '')) or '\n' in (c.get('name', '') + c.get('value', '')):
            continue
        expires = int(c['expires']) if c.get('expires') and c['expires'] > 0 else 0
        lines.append('\t'.join([('#HttpOnly_' if c.get('httpOnly') else '') + domain,
                                'TRUE' if domain.startswith('.') else 'FALSE', c.get('path') or '/',
                                'TRUE' if c.get('secure') else 'FALSE', str(expires), c.get('name', ''), c.get('value', '')]))
    return '\n'.join(lines) + '\n'


def youtube_cookies():
    """A temporary cookies file with the YouTube and Google cookies of the tool's own Chrome (never the
    user's everyday browser), for one more try after YouTube refused a download; None when switched off
    (CUTTINGS_YTDLP_COOKIES=0) or there are none. The caller deletes it (its folder) after use. Read through
    Chrome itself, so macOS does not ask for the Keychain."""
    if os.environ.get('CUTTINGS_YTDLP_COOKIES', '1').strip() == '0':
        return None
    with state.session.browser_lock():
        browser = state.session.get_browser(config.GOOGLE_URL)
        cookies = browser.execute_cdp_cmd('Network.getAllCookies', {}).get('cookies') or []
        if not any((c.get('domain') or '').lstrip('.').endswith('youtube.com') for c in cookies):
            # a first visit gives YouTube's visitor cookies, which is often what its check wants
            browser.get('https://www.youtube.com/')
            _time.sleep(2)
            cookies = browser.execute_cdp_cmd('Network.getAllCookies', {}).get('cookies') or []
    return cookie_file([c for c in cookies if _cookie_wanted(c.get('domain'))])


def provider_for(url):
    """What gives download_video a cookies file for url when the site refuses without one: YouTube's, a
    signed-in site's (only once the tool is signed in there), or None."""
    if is_youtube(url):
        return youtube_cookies
    key = accounts.site_of(url)
    if key and os.path.isdir(accounts_browsers.home_of(key)) and accounts_browsers.status(key)['signed_in']:
        return lambda: cookie_file(accounts_browsers.session_cookies(key, url))
    return None


def cookie_file(wanted):
    """A temporary cookies file (0600, in a folder of its own: the caller deletes the folder), or None."""
    if not wanted:
        return None
    folder = tempfile.mkdtemp(prefix='cuttings-cookies-')
    path = os.path.join(folder, 'cookies.txt')
    with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), 'w', encoding='utf-8') as f:
        f.write(netscape_cookies(wanted))
    return path
