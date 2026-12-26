"""The signed-in sites' browsers: per site (X, Facebook) one real Chrome for the computer with a profile of
its own, started hidden, shared by every session - the Google browser's class pointed at another folder
(~/.cuttings/accounts/<site>/) - and one lane of its own: requests spaced, an hourly cap, and
nothing sent while the site's security check waits for the user (the lane's CAPTCHA rule).

The user signs in by hand in the window (sign_in); the tool never handles the password. Every address
the tool opens there passes accounts.refused_address first, so nothing acts for the account."""

import os
import shutil
import threading
import time

from mcp.server.mcpserver.exceptions import ToolError

from cuttings.browser import accounts, google_chrome, google_lane, shared_files
from cuttings.mcp_server import state

STEP_GAP = 2            # seconds between two steps of a photo viewer (a person looking through an album)
SCROLL_GAP = 3          # seconds between two scroll loads of a timeline (each is counted as a request)
IDLE = 10 * 60          # a signed-in site's Chrome closes after this long unused (unless its window is shown)
HANDLE_JS = ("var a = document.querySelector('a[data-testid=\"AppTabBar_Profile_Link\"]');"
             "return a ? a.getAttribute('href') : '';")
_made = {}
_made_lock = threading.Lock()


def home_of(key):
    return os.path.join(accounts.HOME, key)


def _setting(key, what, default):
    try:
        return float(os.environ.get('CUTTINGS_%s_%s' % (key.upper(), what), default))
    except ValueError:
        return default


def lane_of(key):
    site = accounts.SITES[key]
    with _made_lock:
        if ('lane', key) not in _made:
            os.makedirs(home_of(key), mode=0o700, exist_ok=True)
            _made[('lane', key)] = google_lane.GoogleLane(
                home_of(key), spacing=_setting(key, 'SPACING', site['spacing']),
                per_hour=int(_setting(key, 'PER_HOUR', site['per_hour'])), name=site['name'],
                cap_setting='CUTTINGS_%s_PER_HOUR' % key.upper(),
                steps_per_hour=int(_setting(key, 'STEPS_PER_HOUR', site.get('steps_per_hour') or 0)) or None,
                steps_setting='CUTTINGS_%s_STEPS_PER_HOUR' % key.upper())
        return _made[('lane', key)]


def available():
    """'' when signed-in browsing works here, else why not."""
    google = state.session.google
    return '' if google is not None else (state.session.google_note or 'not available on this computer')


def browser_of(key):
    """The site's Chrome (not started until used)."""
    why = available()
    if why:
        raise ToolError('Signing in to %s needs the real Google Chrome on macOS (%s).' % (accounts.SITES[key]['name'], why))
    google = state.session.google
    lane = lane_of(key)
    with _made_lock:
        if ('browser', key) not in _made:
            _made[('browser', key)] = google_chrome.GoogleBrowser(
                lane, home=home_of(key), seed_profile=None, accept_language=google.accept_language,
                language=google.language, upstream=google.upstream, allow_private=google.allow_private, idle=IDLE)
        return _made[('browser', key)]


def _driver(browser):
    """The site's Chrome, attached. While its window is shown for the user (a sign-in), its tabs are left
    alone: the site's sign-in may have opened a popup."""
    return browser.attach(one_tab=not browser.pinned())


def detach_all():
    """At shutdown: let go of the sites' Chromes (their keepers close them when idle)."""
    for (kind, _), made in list(_made.items()):
        if kind == 'browser':
            made.detach()


# ------------------------------------------------------------------ what is known without starting Chrome
def _record_path(key):
    return os.path.join(home_of(key), 'account.json')


def record(key):
    return shared_files.read_json(_record_path(key))


def _save_record(key, **facts):
    os.makedirs(home_of(key), mode=0o700, exist_ok=True)
    current = record(key)
    current.update(facts)
    shared_files.write_json(_record_path(key), current)


def status(key):
    """{'signed_in', 'handle', 'since', 'expires', 'checkpoint', 'recent', 'running'} - read from files only."""
    rec = record(key)
    profile = os.path.join(home_of(key), 'profile')
    stored = accounts.stored_session(key, profile) if os.path.isdir(profile) else None
    lane = lane_of(key) if os.path.isdir(home_of(key)) else None
    lane_state = lane.state() if lane else {}
    now = time.time()
    running = bool(shared_files.read_json(os.path.join(home_of(key), 'browser.json')).get('pid'))
    confirmed = bool(rec.get('signed_in_at')) and not rec.get('ended_at')
    if accounts.SITES[key].get('session_values'):   # a value says it (unreadable offline): the confirmed sign-in too
        stored = stored if confirmed else None
    return {'signed_in': stored is not None or (confirmed and running), 'handle': rec.get('handle') or '',
            'since': rec.get('signed_in_at'), 'expires': stored, 'checkpoint': bool(lane_state.get('captcha_since')),
            'recent': len([t for t in lane_state.get('recent') or [] if now - t < 3600]), 'running': running,
            'ended': rec.get('ended_at')}


def describe(key):
    site, now = accounts.SITES[key], status(key)
    if now['checkpoint']:
        return ('%s: its security check waits for the user in the %s window (nothing is sent to %s until it is '
                'dealt with)' % (site['name'], site['name'], site['name']))
    pace = '%d request%s in the last hour (limit %d, %g s apart)' % (
        now['recent'], '' if now['recent'] == 1 else 's', lane_of(key).per_hour, lane_of(key).spacing)
    if not now['signed_in']:
        if not site['session_needed']:
            return '%s: read logged out; %s' % (site['name'], pace)
        ended = ' (the session ended %s)' % google_lane.ago(time.time() - now['ended']) if now['ended'] else ''
        return '%s: not signed in%s' % (site['name'], ended)
    who = ' as %s' % now['handle'] if now['handle'] else ''
    since = ' since %s' % time.strftime('%d %b', time.localtime(now['since'])) if now['since'] else ''
    return '%s: signed in%s%s; %s' % (site['name'], who, since, pace)


def status_line():
    """One line for session_status."""
    known = [key for key in sorted(accounts.SITES) if os.path.isdir(home_of(key))]
    if not known:
        return 'Signed-in sites: none (sign_in("x") lets the tool read X signed in, with an account made for it)'
    return 'Signed-in sites: ' + '; '.join(describe(key) for key in known)


# ------------------------------------------------------------------ sign in / out
def _checkpoint_solved(key, browser):
    """For the lane: True when the page left the security check, False when it still shows it, None when
    the site's Chrome is not running."""
    if not browser.running():
        return None
    try:
        driver = _driver(browser)
        return not accounts.checkpoint(key, driver.current_url, driver.page_source)
    except Exception:
        return None


def _mark_checkpoint(key):
    lane = lane_of(key)
    lane.change(lambda s: s.update(captcha_since=lane.clock(), last_captcha=lane.clock()))
    lane.log({'kind': 'checkpoint', 'outcome': 'the site shows its security check'})


def confirm(key):
    """(signed in, handle, checkpoint shown) - from the running Chrome's cookies (no request), else from
    the profile's stored cookies."""
    browser = browser_of(key)
    if not browser.running():
        return status(key)['signed_in'], record(key).get('handle') or '', False
    with browser.thread_lock:
        driver = _driver(browser)
        cookies = driver.execute_cdp_cmd('Network.getAllCookies', {}).get('cookies') or []
        try:
            url, source = driver.current_url, driver.page_source
        except Exception:
            url, source = '', ''
        handle = ''
        if key == 'x':
            try:
                handle = (driver.execute_script(HANDLE_JS) or '').strip('/')
            except Exception:
                pass
    shown = accounts.checkpoint(key, url, source)
    if shown:
        _mark_checkpoint(key)
    return accounts.signed_in(key, cookies), ('@' + handle if handle else ''), shown


def open_sign_in(key):
    """The site's window in front at its login page, kept shown until the sign-in is confirmed."""
    site, browser, lane = accounts.SITES[key], browser_of(key), lane_of(key)
    with browser.thread_lock:
        try:
            with lane.turn('open', site['login'], 'sign_in', lambda: _checkpoint_solved(key, browser)):
                _driver(browser).get(site['login'])
        except google_lane.GoogleCaptcha:
            pass        # the window shows the site's check: that is what the user is shown
        except google_lane.GooglePaused as paused:
            raise ToolError(paused.message())
        browser.set_pinned(True)
        browser.show()


def finish_sign_in(key, handle):
    browser = browser_of(key)
    _save_record(key, signed_in_at=record(key).get('signed_in_at') or time.time(), confirmed_at=time.time(),
                 handle=handle or record(key).get('handle') or '', ended_at=None)
    browser.set_pinned(False)
    browser.hide()


def sign_out(key):
    """Remove the site's session from this computer: its Chrome closed, its profile deleted."""
    if os.path.isdir(home_of(key)) and not available():
        browser_of(key).close()
    with _made_lock:
        _made.pop(('browser', key), None)
    shutil.rmtree(os.path.join(home_of(key), 'profile'), ignore_errors=True)
    try:
        os.remove(_record_path(key))
    except OSError:
        pass


# ------------------------------------------------------------------ reading, and the session for downloads
def read_page(key, url, read, tool=None):
    """read(driver) on url in the site's signed-in Chrome, hidden, in the site's lane. Refused addresses are
    never opened; further pages the reader loads are refused the same way and counted; a security check
    stops all traffic to the site until the user has dealt with it; a login page marks the session ended."""
    site = accounts.SITES[key]
    why = accounts.refused_address(key, url)
    if why:
        raise ToolError('Not opened: %s.' % why)
    signed = status(key)['signed_in']
    if site['session_needed'] and not signed:
        raise ToolError('The tool is not signed in to %s: sign_in("%s") first.' % (site['name'], key))
    browser, lane = browser_of(key), lane_of(key)
    with browser.thread_lock:
        try:
            with lane.turn('read', url, tool, lambda: _checkpoint_solved(key, browser)) as turn:
                driver = _driver(browser)
                if not browser.pinned():
                    browser.hide()
                original, opened = driver.get, [0]

                def get(address, *args, **kwargs):
                    refused = accounts.refused_address(key, address)
                    if refused:
                        raise ToolError('Not opened: %s.' % refused)
                    if opened[0]:
                        turn.next_page()
                    opened[0] += 1
                    return original(address, *args, **kwargs)
                driver.get = get
                driver.scrolled = lambda: turn.next_page(SCROLL_GAP)   # the page loaded more as it was scrolled
                driver.stepped = lambda: turn.next_step(STEP_GAP)      # a viewer's "next" inside the page
                try:
                    driver.get(url)
                    landed = driver.current_url
                    if accounts.checkpoint(key, landed, driver.page_source):
                        turn.outcome = 'captcha'
                        raise google_lane.GoogleCaptcha()
                    if accounts.login_wall(key, landed):
                        if not signed:
                            raise ToolError('%s asks to log in for this page; the tool reads it logged out only. '
                                            'sign_in("%s") with an account made for the tool would open it.' % (site['name'], key))
                        _save_record(key, ended_at=time.time())
                        raise ToolError('%s signed the tool out (its login page came back): sign_in("%s") again.'
                                        % (site['name'], key))
                    result = read(driver)
                finally:
                    driver.get = original
                browser.touch()
                return result
        except google_lane.GoogleCaptcha:
            browser.show()
            raise ToolError('%s shows a security check in its window: ask the user to deal with it there. Nothing '
                            'more is sent to %s until then (from any session).' % (site['name'], site['name']))
        except google_lane.GooglePaused as paused:
            raise ToolError(paused.message())


def session_cookies(key, url):
    """This site's cookies from its signed-in Chrome (read from Chrome: no request), for one download that
    the site refused without them; counted in the site's lane. [] when not signed in or paused."""
    if available() or not status(key)['signed_in']:
        return []
    browser, lane = browser_of(key), lane_of(key)
    try:
        with browser.thread_lock:
            with lane.turn('download', url, 'download', lambda: _checkpoint_solved(key, browser)):
                cookies = _driver(browser).execute_cdp_cmd('Network.getAllCookies', {}).get('cookies') or []
    except (google_lane.GoogleCaptcha, google_lane.GooglePaused):
        return []
    return accounts.site_cookies(key, cookies)
