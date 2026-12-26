"""Signed-in sites (X, Facebook): what each one is, what the tool may open there, and what its pages say.
No network here. The session itself lives in a Chrome profile of its own per site, which the user signs
in by hand (sign_in): the tool never sees, types or stores a password.

Read-only by construction: the tool opens addresses and reads pages on these sites. Addresses that act
for the account (compose, messages, settings, share dialogs, log out) or that the account's owner is
told about (Stories) are refused before anything is sent.

The page signs below (checkpoints, login walls) were written from the sites' known addresses, NOT
measured on a live account yet: the first signed-in run is where they get checked."""

import os
import shutil
import sqlite3
import tempfile
import time
from urllib.parse import urlparse

HOME = os.path.expanduser(os.environ.get('CUTTINGS_ACCOUNTS_HOME', '~/.cuttings/accounts'))
CHROME_EPOCH = 11644473600          # seconds from 1601-01-01 (Chrome's cookie times) to 1970-01-01

SITES = {
    'x': {
        'name': 'X', 'domains': ('x.com', 'twitter.com'),
        'login': 'https://x.com/i/flow/login', 'home': 'https://x.com/home',
        'session_cookies': ('auth_token',),     # set once signed in; X's login page has none
        'spacing': 20, 'per_hour': 60,          # one request every 20 s at most, 60 an hour
        'refused': ('/compose', '/messages', '/settings', '/intent', '/share', '/logout', '/notifications',
                    '/i/flow', '/i/bookmarks', '/i/grok', '/i/premium', '/i/verified', '/i/communitynotes'),
        'checkpoints': ('/account/access', '/account/suspended', '/i/flow/consent_flow', 'arkose'),
        'check_texts': ('your account is locked', 'your account has been locked'),
        'login_walls': ('/i/flow/login', '/login'),
        'session_needed': True,
    },
    'facebook': {
        'name': 'Facebook', 'domains': ('facebook.com', 'fb.com', 'fb.watch'),
        'login': 'https://www.facebook.com/login/', 'home': 'https://www.facebook.com/',
        'session_cookies': ('c_user', 'xs'),
        'spacing': 40, 'per_hour': 60,
        'steps_per_hour': 300,      # a photo viewer's "next" inside an open page (measured 14 Dec 2026: no page load)
        'refused': ('/messages', '/settings', '/stories', '/story.php', '/friends', '/notifications', '/sharer',
                    '/dialog', '/logout', '/checkpoint', '/marketplace', '/bookmarks', '/saved'),
        'checkpoints': ('/checkpoint',),
        'check_texts': (),
        'login_walls': ('/login',),
        'session_needed': True,
    },
    'tiktok': {     # measured 10 Dec 2026: its Videos search tab and profiles read logged out (12 / 15 videos)
        'name': 'TikTok', 'domains': ('tiktok.com',),
        'login': 'https://www.tiktok.com/login', 'home': 'https://www.tiktok.com/',
        'session_cookies': ('sessionid',),
        'spacing': 20, 'per_hour': 40,
        'refused': ('/upload', '/messages', '/inbox', '/setting', '/logout', '/live', '/coin', '/tiktokstudio',
                    '/friends', '/following', '/business-suite'),
        'checkpoints': ('/captcha', 'verify'),
        'check_texts': ('drag the slider', 'verify to continue', 'captcha-verify-container'),
        'login_walls': ('/login',),
        'session_needed': False,        # read logged out; sign_in only for what needs an account
    },
    'pinterest': {  # measured 10 Dec 2026: logged out, search is gated and a pin's page redirects to Explore
        'name': 'Pinterest',
        'domains': ('pinterest.com', 'pinterest.co.uk', 'pinterest.fr', 'pinterest.de', 'pinterest.es',
                    'pinterest.it', 'pinterest.ca', 'pinterest.com.au', 'pinterest.com.mx', 'pin.it'),
        'login': 'https://www.pinterest.com/login/', 'home': 'https://www.pinterest.com/',
        'session_cookies': ('_auth',), 'session_values': {'_auth': '1'},   # _auth is 0 for a visitor (to verify)
        'spacing': 20, 'per_hour': 40,
        'refused': ('/pin-builder', '/pin-creation-tool', '/idea-pin-builder', '/settings', '/business', '/analytics',
                    '/inbox', '/messages', '/notifications', '/logout', '/ads', '/edit', '/_/_/'),
        'checkpoints': ('/checkpoint', '/challenge'),
        'check_texts': ('unusual activity', 'verify your identity', 'confirm it\'s you'),
        'login_walls': ('/login',),
        'session_needed': True,
    },
}


def names():
    """'x, facebook' for messages."""
    return ', '.join(sorted(SITES))


def site_key(name):
    """The key of a site given as 'x', 'X', 'twitter', 'facebook', 'fb' - or None."""
    name = (name or '').strip().lower()
    aliases = {'twitter': 'x', 'fb': 'facebook', 'meta': 'facebook'}
    name = aliases.get(name, name)
    return name if name in SITES else None


def _host(url):
    return (urlparse(url or '').hostname or '').lower()


def site_of(url):
    """The key of the signed-in site an address belongs to, or None."""
    host = _host(url)
    for key, site in SITES.items():
        if any(host == d or host.endswith('.' + d) for d in site['domains']):
            return key
    return None


def refused_address(key, url):
    """Why the tool does not open this address on a signed-in site (it would act for the account, or
    tell someone that the account looked), or ''."""
    site = SITES[key]
    if site_of(url) != key:
        return '%s is not on %s' % (url, site['name'])
    path = (urlparse(url).path or '/').lower()
    for start in site['refused']:
        if path == start or path.startswith(start + '/') or path.startswith(start + '.') or path.startswith(start + '?'):
            return ('%s is a page that acts for the account or that its owner sees (%s): the tool only reads '
                    'posts and profiles on %s' % (url, start, site['name']))
    return ''


def checkpoint(key, url, source=''):
    """True when the page is the site's security check or lock page: nothing more is sent to the site
    until the user has dealt with it in the window."""
    site = SITES[key]
    where = (urlparse(url or '').path or '').lower() + ' ' + (url or '').lower()
    if any(sign in where for sign in site['checkpoints']):
        return True
    text = (source or '')[:200000].lower()
    if key == 'facebook':
        return '/checkpoint/' in text and 'security check' in text
    return any(sign in text for sign in site['check_texts'])


def login_wall(key, url):
    """True when the site sent the browser to its login page: the session ended."""
    path = (urlparse(url or '').path or '').lower()
    return site_of(url) == key and any(path.startswith(p) for p in SITES[key]['login_walls'])


def signed_in(key, cookies, now=None):
    """True when Chrome's cookies (CDP format) hold this site's session cookies, unexpired."""
    now = time.time() if now is None else now
    site = SITES[key]
    found = set()
    for cookie in cookies or []:
        domain = (cookie.get('domain') or '').lstrip('.').lower()
        if not any(domain == d or domain.endswith('.' + d) for d in site['domains']):
            continue
        expires = cookie.get('expires') or 0
        name, wanted = cookie.get('name'), site.get('session_values', {}).get(cookie.get('name'))
        if name in site['session_cookies'] and cookie.get('value') and (expires <= 0 or expires > now) \
                and (wanted is None or cookie['value'] == wanted):
            found.add(name)
    return found == set(site['session_cookies'])


def site_cookies(key, cookies):
    """Only this site's cookies, for a download that needs the session."""
    domains = SITES[key]['domains']
    return [c for c in cookies or [] if any((c.get('domain') or '').lstrip('.').lower() == d
                                            or (c.get('domain') or '').lstrip('.').lower().endswith('.' + d)
                                            for d in domains)]


def cookie_files(profile):
    """Chrome keeps cookies in Default/Network/Cookies (newer) or Default/Cookies."""
    return [p for p in (os.path.join(profile, 'Default', 'Network', 'Cookies'), os.path.join(profile, 'Default', 'Cookies'))
            if os.path.isfile(p)]


def stored_session(key, profile, now=None):
    """When a session for the site is stored in the profile, without starting Chrome: the latest expiry
    (Unix time) of its session cookies, 0 when one is a browser-session cookie, None when not all of them
    are there. Reads names and expiry dates only - the values are encrypted and are never read here."""
    now = time.time() if now is None else now
    wanted = SITES[key]['session_cookies']
    domains = SITES[key]['domains']
    for path in cookie_files(profile):
        folder = tempfile.mkdtemp(prefix='cuttings-cookie-dates-')
        try:
            copy = os.path.join(folder, 'Cookies')
            shutil.copyfile(path, copy)           # Chrome holds the file open: read a copy
            for extra in ('-wal', '-journal'):
                if os.path.isfile(path + extra):
                    shutil.copyfile(path + extra, copy + extra)
            connection = sqlite3.connect(copy)
            try:
                rows = connection.execute('SELECT host_key, name, expires_utc FROM cookies WHERE name IN (%s)'
                                          % ','.join('?' * len(wanted)), wanted).fetchall()
            finally:
                connection.close()
        except (OSError, sqlite3.Error):
            continue
        finally:
            shutil.rmtree(folder, ignore_errors=True)
        latest = {}
        for host, name, expires in rows:
            host = (host or '').lstrip('.').lower()
            if not any(host == d or host.endswith('.' + d) for d in domains):
                continue
            when = (expires / 1e6 - CHROME_EPOCH) if expires else 0
            if when and when < now:
                continue
            latest[name] = max(latest.get(name, -1), when)
        if set(latest) == set(wanted):
            return 0 if any(v == 0 for v in latest.values()) else max(latest.values())
    return None
