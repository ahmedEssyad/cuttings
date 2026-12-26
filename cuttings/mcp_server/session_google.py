"""Google pages through the Google lane and Google's own hidden browser."""

from mcp.server.mcpserver.exceptions import ToolError

from cuttings.browser import google_lane
from cuttings.mcp_server import config, failures, state


class GoogleMixin:
    """Google pages through the Google lane and Google's own hidden browser."""

    def google_page(self, url, read, tool=None):
        """read(browser) of one Google results page, holding the Google lane the whole time (the Google
        browser has one tab, shared by every session on the computer)."""
        return self._google(url, lambda browser, visible: read(browser), url=url, tool=tool,
                            fallback=lambda: read(self.open_google(url)))

    def google_search(self, run, what='', tool=None):
        """run(browser, visible) searches Google with the tools' own code, in the Google lane."""
        return self._google(what or 'search', run, tool=tool, fallback=lambda: self._session_search(run))

    def _google(self, what, work, url=None, tool=None, fallback=None):
        google = self.google
        try:
            with self.lane.turn('search', what, tool, google.captcha_solved if google else self._captcha_solved) as turn:
                if google is None:
                    turn.via = 'session browser (%s)' % self.google_note
                    try:
                        with state.paced(self.browser, turn):
                            return fallback()
                    except ToolError:
                        if self.captcha_shown():
                            turn.outcome = 'captcha'
                        raise
                turn.via = 'google browser'
                with google.thread_lock:
                    driver = google.attach()
                    if not google.pinned():
                        google.hide()
                    with state.paced(driver, turn):
                        if url is not None:
                            driver.get(url)
                            self.images.settle(driver)
                        results = None if url is not None and google.blocked(driver) else work(driver, False)
                    if google.blocked(driver):
                        raise google_lane.GoogleCaptcha()
                    google.touch()
                    return results
        except google_lane.GoogleCaptcha:
            raise self.google_captcha()
        except google_lane.GooglePaused as paused:
            raise ToolError(paused.message())

    def google_captcha(self):
        """The CAPTCHA is on the Google browser's page: show it to the user (no new request)."""
        if self.google is not None and self.mode != 'hidden' and self.google.show():
            return ToolError(failures.captcha_message(
                'Google asks to confirm that a person is searching.', "The Google browser's window",
                ', from any session'))
        waiting = self.check_waiting()
        if waiting:
            self.present_check()
            return ToolError(waiting)
        return ToolError('CAPTCHA shown by Google, and there is no window to solve it in (%s). No Google request is '
                         'made for an hour or more.' % (
                             'CUTTINGS_BROWSER=hidden: set it to auto so the user can solve it in a window'
                             if self.mode == 'hidden' else 'the browser that showed it is not running'))

    def _captcha_solved(self):
        """Without the Google browser: the session browser no longer shows the CAPTCHA, or None."""
        if self.browser is None:
            return None
        return not self.captcha_shown()

    def open_google(self, url):
        """Open a Google results page. A CAPTCHA in hidden Chrome (auto mode) opens the window for the
        user and Google stays there for the session; if it is still shown, Claude is told to ask the
        user."""
        for attempt in (1, 2):
            browser = self.get_browser(url)
            self.pace_google()
            if self.images.open_search_page(browser, url, self.browser_visible, 0):
                return browser
            if attempt == 2 or not self.escalate(url):
                raise self.captcha_error()

    def _session_search(self, run):
        """Without the Google browser: run in the session's Chrome. A CAPTCHA in hidden Chrome (auto mode)
        is retried once in the window."""
        for attempt in (1, 2):
            browser = self.get_browser(config.GOOGLE_URL)
            self.pace_google()
            results = run(browser, self.browser_visible)
            if results or not self.captcha_shown():
                return results
            if attempt == 2 or not self.escalate(config.GOOGLE_URL):
                raise self.captcha_error()
