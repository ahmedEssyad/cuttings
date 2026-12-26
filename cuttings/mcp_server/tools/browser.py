"""browser: the Chrome window, shown, hidden or closed."""

from mcp.server.mcpserver.exceptions import ToolError

from cuttings.browser import accounts, google_lane
from cuttings.mcp_server import app, failures, safety, state


@app.server.tool(structured_output=False)
def browser(action: str, url: str | None = None, google: bool = False) -> str:
    """The tool's Chrome window. action:
    show: open it in front, e.g. so the user can log in to a site (logins are kept in the Chrome profile) or look
    at something. url: a page to open in it (public http(s) only). It stays in front until hide. google=True shows
    the Google browser instead - the one real Chrome every Google search on this computer goes through - e.g. for
    the user to sign it in to a Google account made for it (url defaults to Google's sign-in page).
    hide: go back to hidden Chrome. Logins and solved checks stay in the profile. Sites that needed the window get
    another try hidden; the window comes back if they refuse it again.
    close: close this session's Chrome; it opens again on the next step. google=True also closes the Google
    browser (shared by every session on the computer).
    A window that shows a CAPTCHA for the user is neither hidden nor closed: the user solves it there, or closes
    it themselves."""
    if action == 'show':
        return _show(url, google)
    if action == 'hide':
        return _hide()
    if action == 'close':
        return _close(google)
    raise ToolError("action is 'show', 'hide' or 'close'.")


def _show(url, google):
    if state.session.mode == 'hidden':
        raise ToolError('The browser is set to stay hidden (CUTTINGS_BROWSER=hidden).')
    if url:
        safety.check_url(url)
        site = accounts.site_of(url)
        if site:
            raise ToolError('To sign the tool in to %s, use sign_in("%s"): it has its own window and profile, '
                            'reads there at a calm pace and never acts for the account.' % (accounts.SITES[site]['name'], site))
    if google:
        if state.session.google is None:
            raise ToolError('There is no separate Google browser here (%s): Google is searched in the session\'s '
                            'Chrome, which browser(action="show") opens.' % state.session.google_note)
        target = url or 'https://accounts.google.com/'
        try:
            with state.session.lane.turn('open', target, 'browser', state.session.google.captcha_solved):
                with state.session.google.thread_lock:
                    state.session.google.attach().get(target)
        except google_lane.GoogleCaptcha:
            pass   # its window shows the CAPTCHA: that is what the user is shown
        except google_lane.GooglePaused as paused:
            raise ToolError(paused.message())
        state.session.google.set_pinned(True)
        state.session.google.show()
        return ('The Google browser is open in front at %s. Ask the user to do what is needed there (for example '
                'sign in to a Google account made for this tool - not their own), then call browser(action="hide"). '
                'It stays signed in for every session.' % target)
    with state.session.browser_lock():
        state.session.pinned_visible = True
        browser = state.session.get_browser(url, visible=True)
        if url:
            try:
                browser.get(url)
            except Exception:
                pass
            state.session.check_landing()
        state.session.present()
    return ('The Chrome window is open in front%s. Ask the user to do what is needed there (for example log in), '
            'then continue; browser(action="hide") goes back to hidden.' % (' at ' + url if url else ''))


def _hide():
    _keep_a_waiting_check()
    kept = ''
    if state.session.google is not None and state.session.google.running():
        state.session.google.set_pinned(False)
        if _google_captcha_waiting():
            kept = " The Google browser's window stays: its CAPTCHA waits for the user."
        else:
            state.session.google.hide()
    if state.session.mode == 'visible':
        return 'The browser is set to always show its window (CUTTINGS_BROWSER=visible).' + kept
    state.session.pinned_visible = False
    state.session.visible_sites.clear()
    state.session.close_browser()
    return 'Chrome will run hidden from the next step.' + kept


def _keep_a_waiting_check():
    """A window that shows a check for the user is never closed by a tool: the user solves it or closes it."""
    with state.session.lock:
        waiting = state.session.check_waiting()
        if waiting:
            state.session.present_check()
            raise ToolError('Not closed. ' + waiting)


def _google_captcha_waiting():
    """True while the Google browser's page shows the CAPTCHA the lane waits on."""
    return state.session.lane.captcha_waiting() and state.session.google.captcha_solved() is False


def _close(google):
    _keep_a_waiting_check()
    if google and state.session.google is not None and _google_captcha_waiting():
        state.session.google.show()
        raise ToolError('Not closed. ' + failures.captcha_message(
            'Google asks to confirm that a person is searching.', "The Google browser's window", ', from any session'))
    state.session.close_browser()
    if google and state.session.google is not None:
        state.session.google.close()
        return 'Chrome and the Google browser closed.'
    return 'Chrome closed.'
