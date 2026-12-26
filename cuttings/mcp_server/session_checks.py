"""A check a person can solve (a CAPTCHA, a bot check) shown by one site: its window is kept for the user, and only
that site waits. The window is set aside ('parked') with its own Chrome; every other site is opened in another
Chrome meanwhile (on a copy of the profile, since the parked one holds it). Solved: the parked window becomes the
session's Chrome again, with what the check left in its profile. Closed by the user: it is forgotten."""

import shutil
import subprocess
import sys

from mcp.server.mcpserver.exceptions import ToolError

from cuttings.capture import blocking
from cuttings.mcp_server import failures


class CheckMixin:
    """Checks shown in the session Chrome, the user's turn, and pages that only refuse."""

    parked = None       # {'browser', 'site', 'message', 'profile'}: a window that waits for the user

    def check_shown(self, browser=None):
        """True when the page in Chrome is a check a person can solve (Google's CAPTCHA, a site's bot check -
        also one served with HTTP 403, as Cloudflare's "Just a moment..." is)."""
        browser = self.browser if browser is None else browser
        if browser is None:
            return False
        return self.captcha_shown(browser) or 'bot check' in (blocking.page_blocked_reason(browser) or '') or \
            blocking.challenge_shown(browser)

    def plain_refusal(self):
        """True when the page only refuses (access denied, rate limited) with no check and no login on it."""
        reason = blocking.page_blocked_reason(self.browser) or '' if self.browser is not None else ''
        if not any(word in reason for word in ('denied access', 'rate limiting')):
            return False
        try:
            return not self.check_shown() and not blocking.login_overlay_shown(self.browser)
        except Exception:
            return False

    def check_waiting(self, url=None):
        """The message of the check that waits for the user, or None: there is none, the user solved it, or
        closed its window. With url: only when url is on the site that shows the check - the others go on."""
        with self.lock:
            parked = self.parked
            if parked is None:
                return None
            try:
                parked['browser'].current_url    # the user may have closed the window
                shown = self.check_shown(parked['browser'])
            except Exception:
                self.parked = None
                return None
            if not shown:
                self.unpark()
                return None
            if url is not None and failures.site(url) != parked['site']:
                return None
            return parked['message']

    def park(self, message):
        """Keep the window that shows a check for the user, and let the session open other sites elsewhere."""
        try:
            site = failures.site(self.browser.current_url)
        except Exception:
            site = ''
        self.parked = {'browser': self.browser, 'site': site, 'message': message,
                       'profile': self.profile_copy or self.chrome_profile}
        self.browser, self.browser_visible = None, False

    def unpark(self):
        """The check was solved: its window becomes the session's Chrome again (its profile holds what the
        check left), and the Chrome used meanwhile is closed."""
        parked, self.parked = self.parked, None
        if self.browser is not None:
            try:
                self.browser.quit()
            except Exception:
                pass
        if self.profile_copy and self.profile_copy != parked['profile']:
            self.drop_profile_copy()
        if parked['profile'] != self.chrome_profile:
            self.profile_copy = parked['profile']
        self.browser, self.browser_visible = parked['browser'], True

    def parked_profile(self):
        return self.parked['profile'] if self.parked else None

    def close_parked(self):
        """At the end of the session: the window kept for a check closes too."""
        parked, self.parked = self.parked, None
        if parked is not None:
            try:
                parked['browser'].quit()
            except Exception:
                pass
            if parked['profile'] not in (self.chrome_profile, self.profile_copy):
                shutil.rmtree(parked['profile'], ignore_errors=True)

    def needs_user(self, what):
        """Message for Claude when the user has to act in the browser. A check keeps its window (and only its
        site waits) until it is gone from the page (check_waiting)."""
        if self.browser_visible and self.check_shown():
            self.present()
            message = failures.captcha_message(what)
            if self.parked is not None:
                # one window waits for the user already: this site is left, not a second window
                site = failures.site(self.browser.current_url)
                self.close_browser()
                return ToolError('%s A check also shows on %s, and one already waits for the user on %s: this '
                                 'site is left for now (refused); other sites go on.'
                                 % (what, site, self.parked['site']))
            self.park(message)
            return ToolError(message + ' Only %s waits: other sites are read meanwhile in another, hidden Chrome.'
                             % (self.parked['site'] or 'that site'))
        if self.browser_visible and self.plain_refusal():
            # a 403 or a rate limit with nothing on the page to solve or sign in to: the window helps no one
            # (openai.com was left open in front)
            url = self.browser.current_url if self.browser is not None else ''
            from cuttings.mcp_server import refused_sites     # (state imports this module)
            refused_sites.remember(url, blocking.page_blocked_reason(self.browser))
            self.visible_sites.discard(failures.site(url))
            if self.mode == 'auto' and not self.pinned_visible:
                self.close_browser()
            return ToolError('%s Refused in a visible window too, with nothing there for the user to do (no check to '
                             'solve, no login): this site does not let the tool in, and the window was closed. Use '
                             "another source, such as another outlet's report of it." % what)
        if self.browser_visible:
            self.present()
            return ToolError('%s The Chrome window is open in front: ask the user to do it there, then call '
                             'this tool again.' % what)
        return ToolError('%s%s Chrome is hidden (CUTTINGS_BROWSER=hidden): set CUTTINGS_BROWSER=auto or visible so the '
                         'user can do it in a window.' % ('CAPTCHA shown: ' if self.check_shown() else '', what))

    def present(self, browser=None):
        """Bring the Chrome window to the front so the user sees it. Needed right before asking the user
        to act: macOS gives the focus back to the previous app when a page finishes loading. browser: the
        window kept for a check, else the session's (when it has a window)."""
        if browser is None:
            browser = self.browser if self.browser_visible else None
        if browser is None:
            return
        try:
            browser.execute_cdp_cmd('Page.bringToFront', {})
        except Exception:
            pass
        if sys.platform == 'darwin':
            # our Chrome is a separate process (its own profile): raise exactly that one, never the
            # user's everyday Chrome
            try:
                driver = browser.service.process.pid
                children = subprocess.run(['pgrep', '-P', str(driver)], capture_output=True, text=True,
                                          timeout=5).stdout.split()
                for pid in children:
                    subprocess.run(['osascript', '-e', 'tell application "System Events" to set frontmost of '
                                    '(first process whose unix id is %d) to true' % int(pid)],
                                   capture_output=True, timeout=5)
            except Exception:
                pass

    def present_check(self):
        """Bring the window that waits for the user to the front."""
        if self.parked is not None:
            self.present(self.parked['browser'])
