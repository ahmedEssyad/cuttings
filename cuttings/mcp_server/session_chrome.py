"""The session Chrome: starting it, hidden or shown, and when the user is needed."""

import os
import shutil
import time as _time
from contextlib import contextmanager

from mcp.server.mcpserver.exceptions import ToolError

from cuttings.browser import chrome_profile
from cuttings.capture import page_shots
from cuttings.mcp_server import config, failures, safety


class ChromeMixin:
    """The session Chrome: starting it, hidden or shown, and when the user is needed."""

    @contextmanager
    def browser_lock(self):
        """Use of Chrome, one tool at a time. A tool waits at most BROWSER_WAIT seconds, so one stuck
        page cannot block every tool for ever (browser(action="close") resets it)."""
        if not self.lock.acquire(timeout=config.BROWSER_WAIT):
            raise ToolError('Chrome is busy with another task (or stuck on a page). Try again in a moment, '
                            'or call browser(action="close") to reset it.')
        try:
            yield
        finally:
            self.last_used = _time.time()
            self.lock.release()

    def pace_google(self):
        """A little time between Google result pages makes CAPTCHAs less likely."""
        wait = self.last_google + config.GOOGLE_SPACING - _time.time()
        if wait > 0:
            _time.sleep(wait)
        self.last_google = _time.time()

    def clean_cache(self, max_age=config.CACHE_MAX_AGE):
        """Remove images fetched for contact sheets but never downloaded."""
        folder = os.path.join(self.projects, self.project, '.cache')
        try:
            for name in os.listdir(folder):
                path = os.path.join(folder, name)
                if max_age == 0 or _time.time() - os.path.getmtime(path) > max_age:
                    os.remove(path)
        except OSError:
            pass

    def check_landing(self):
        """After opening a page: refuse it if a redirect led to a local or private address."""
        landed = self.browser.current_url
        problem = safety.url_problem(landed)
        if problem and not landed.startswith(('about:', 'data:')):
            try:
                self.browser.get('about:blank')
            except Exception:
                pass
            raise ToolError('Refused: the page redirected to %s, and %s.' % (landed, problem))
        return landed

    # ---- browser ----
    def want_visible(self, url=None):
        if self.mode == 'visible' or (self.mode == 'auto' and self.pinned_visible):
            return True
        if self.mode == 'hidden':
            return False
        return bool(url) and failures.site(url) in self.visible_sites

    def get_browser(self, url=None, visible=None):
        """The session's Chrome, with a window or hidden as this address needs. Switching starts Chrome
        again with the same profile (about 2.5 s), so logins and solved checks carry over."""
        with self.lock:
            waiting = self.check_waiting(url)
            if waiting:     # this site shows a check kept for the user: it waits; other sites go on
                self.present_check()
                raise ToolError(waiting)
            self.last_used = _time.time()
            desired = self.want_visible(url) if visible is None else visible
            if self.browser is not None:
                try:
                    self.browser.current_url  # still alive?
                    if self.browser_visible == desired:
                        return self.browser
                except Exception:
                    pass
                self.close_browser()
            self.browser = self.start_chrome(desired)
            self.browser_visible = desired
            page_shots.set_screenshot_size(self.browser, 1280)
            if desired:
                try:
                    self.browser.execute_cdp_cmd('Page.bringToFront', {})
                except Exception:
                    pass
            return self.browser

    def profile_to_use(self):
        """The shared profile, or this session's copy of it when another session's Chrome holds it."""
        held = self.parked_profile()     # a window kept for a check holds its profile
        if self.profile_copy and self.profile_copy != held:
            return self.profile_copy
        owner = chrome_profile.lock_owner(self.chrome_profile)
        if owner is None and held != self.chrome_profile:
            return self.chrome_profile
        folder = chrome_profile.copies_folder(self.chrome_profile)
        chrome_profile.remove_stale_copies(folder)
        name = str(os.getpid()) + ('-b' if held and os.path.basename(held) == str(os.getpid()) else '')
        why = (chrome_profile.in_use_message(self.chrome_profile, owner) if owner is not None
               else 'the window kept for the user to solve a check holds it')
        try:
            self.profile_copy = chrome_profile.copy_profile(self.chrome_profile, os.path.join(folder, name))
        except OSError as e:
            raise ToolError('Chrome was not started: %s, and a copy of it could not be made (%s). Close the '
                            'other session (or its Chrome with browser(action="close") there), or set CUTTINGS_CHROME_PROFILE '
                            'to another folder for this session.' % (why, failures.plain_error(e)))
        self.profile_note = 'a copy of the shared profile, made because %s; logins made here stay in this copy, ' \
                            'deleted when the session ends' % why
        return self.profile_copy

    def start_chrome(self, visible):
        """Start Chrome on the profile this session can use. A failure says why (profile in use, Chrome or
        chromedriver missing), instead of guessing."""
        for attempt in (1, 2):
            profile = self.profile_to_use()
            try:
                return self.images.start_browser(
                    None, visible, profile, self.browser_proxy(), self.language,
                    # Chrome skips proxies for localhost unless told not to; WebRTC could open its own
                    # routes around the proxy
                    extra_arguments=['--proxy-bypass-list=<-loopback>'] if self.guard_address else None,
                    extra_prefs={'webrtc.ip_handling_policy': 'disable_non_proxied_udp',
                                 'webrtc.multiple_routes_enabled': False,
                                 'webrtc.nonproxied_udp_enabled': False},
                    exit_on_error=False)
            except Exception as e:
                reason = failures.plain_error(e)
                owner = chrome_profile.lock_owner(profile)
                if attempt == 1 and profile == self.chrome_profile and owner is None and \
                        'chromedriver' not in reason.lower() and os.path.isdir(profile):
                    # the shared profile itself may be damaged: one more try on a fresh copy of it
                    self.profile_copy = chrome_profile.copy_profile(self.chrome_profile, os.path.join(
                        chrome_profile.copies_folder(self.chrome_profile), str(os.getpid())))
                    self.profile_note = ('a copy of the shared profile, made because Chrome did not start on it '
                                         '(%s)' % reason[:160])
                    continue
                if owner is not None and owner[1] != os.getpid():
                    if attempt == 1 and profile == self.chrome_profile:
                        continue  # another session started its Chrome at the same moment: use a copy
                    raise ToolError('Chrome was not started: %s. Close the other session (or its Chrome with '
                                    'browser(action="close") there), or set CUTTINGS_CHROME_PROFILE to another folder.'
                                    % chrome_profile.in_use_message(profile, owner))
                if 'chromedriver' in reason.lower() and ('not found' in reason.lower()
                                                         or 'unable to obtain' in reason.lower()):
                    raise ToolError('Chrome was not started: chromedriver could not be found or downloaded '
                                    '(%s).' % reason)
                raise ToolError('Chrome was not started: %s. Is Google Chrome installed and up to date?'
                                % reason)

    def close_if_idle(self, now=None):
        """Close a hidden Chrome nobody has used for idle_close seconds (it starts again when needed). A
        window stays: the user may be using it. True when Chrome was closed."""
        now = _time.time() if now is None else now
        if (self.browser is None or self.browser_visible or not self.idle_close
                or now - self.last_used < self.idle_close):
            return False
        if not self.lock.acquire(blocking=False):  # a tool is using it
            return False
        try:
            if self.browser is None or self.browser_visible or now - self.last_used < self.idle_close:
                return False
            browser, self.browser = self.browser, None
            try:
                browser.quit()
            except Exception:
                pass
            self.idle_closed += 1
            return True
        finally:
            self.lock.release()

    def drop_profile_copy(self):
        if self.profile_copy:
            shutil.rmtree(self.profile_copy, ignore_errors=True)
            self.profile_copy = None

    def escalate(self, url):
        """Auto mode, hidden Chrome, and the user is needed or the site refused the hidden browser:
        remember the site so it opens in the window from now on. True if a retry in the window makes
        sense."""
        if self.mode != 'auto' or self.browser_visible:
            return False
        self.visible_sites.add(failures.site(url))
        return True

    def close_browser(self):
        """Close Chrome. Works even when another tool is stuck using it: after a short wait it closes
        Chrome anyway, which also ends that tool's wait."""
        locked = self.lock.acquire(timeout=5)
        try:
            browser, self.browser = self.browser, None
            if browser is not None:
                try:
                    browser.quit()
                except Exception:
                    pass
        finally:
            if locked:
                self.lock.release()

    def captcha_error(self):
        return self.needs_user('Google asks to confirm that a person is searching.')

    def captcha_shown(self, browser=None):
        browser = self.browser if browser is None else browser
        try:
            return self.images.is_blocked_page(browser.page_source, browser.current_url)
        except Exception:
            return False
