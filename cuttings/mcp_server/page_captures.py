"""Capturing a page for the screenshot tool: the capture itself, at desktop or phone width, checked, recorded
in the manifest; a desktop and a phone capture of one page recorded as a pair."""
import os
import re
import time as _time

from mcp.server.mcpserver import Image
from mcp.server.mcpserver.exceptions import ToolError

from cuttings.capture.posts.cli import args_list as SHOT_ARGS
from cuttings.capture.posts.client import PageCapture
from cuttings.mcp_server import (
    accounts_browsers, browsing, failures, imaging, metadata, post_lookup, post_text, privacy, searches, state)
from cuttings.search import google_links


class Broken(Exception):
    """A capture that came out broken: shown to the user (reply), neither reused nor recorded."""

    def __init__(self, reply):
        super().__init__('broken capture')
        self.reply = reply


SHARE_LINK = re.compile(r'^https?://(www\.|m\.)?facebook\.com/share/', re.I)


def share_target(url):
    """A Facebook share link (facebook.com/share/p/...) leads logged-out visitors to a login prompt: where it goes,
    read in Facebook's signed-in browser when the tool account is signed in (only the address is read), else
    the link itself."""
    if not SHARE_LINK.match(url or '') or not accounts_browsers.status('facebook').get('signed_in'):
        return url

    def landed(driver):
        end = _time.time() + 10
        while _time.time() < end and SHARE_LINK.match(driver.current_url or ''):
            _time.sleep(0.5)
        return driver.current_url
    try:
        final = accounts_browsers.read_page('facebook', url, landed, tool='screenshot')
    except ToolError:
        return url
    return final if final and not SHARE_LINK.match(final) and 'facebook.com' in final else url


def shot(url, mode, selector, scale, contains, date, theme, cookies, phone=False):
    """(path, message, final address) of the capture of url (kept for the session: the same capture is not
    taken twice). phone: the page a phone gets (page_shots.PHONE). Raises ToolError, or Broken."""
    key = (url, mode, selector, scale, contains, date, theme, bool(phone))
    if key not in state.session.cache or not os.path.isfile(state.session.cache[key][0]):
        folder = state.session.project_dir('screenshots')
        with state.session.browser_lock():
            if google_links.is_google_link(url):
                url = browsing.open_page(url)
            url = share_target(url)
            arguments = searches.search_arguments(SHOT_ARGS, full_page=(mode == 'page'), selector=selector, padding=16,
                                   wait=15, page_timeout=30, cookies=None if cookies == 'ignore' else cookies,
                                   silent_mode=True, scale=scale, contains=contains, post_date=date, theme=theme,
                                   phone=bool(phone))
            flagged = []
            for attempt in (1, 2):
                tool = PageCapture()
                tool.browser = state.session.get_browser(url)
                number = state.session.next_number(folder)
                try:
                    status, message, path = tool.capture(url, folder, number, arguments)
                except Exception as e:
                    state.session.release_number(folder, number)
                    raise ToolError('Could not take the screenshot: %s.' % failures.plain_error(e))
                try:
                    final_url = state.session.check_landing()
                except ToolError:
                    state.session.images.remove_file(path)  # the picture of a page it should not have opened
                    raise
                # the site refused the hidden browser (a check, a login box, or the post is missing)
                refused = (status == 'login_required' or (status == 'blocked' and failures.refused(message))
                           or ('post was not found' in message and not post_lookup.possible(url, contains, date)))
                if refused and attempt == 1 and state.session.escalate(final_url):
                    state.session.images.remove_file(path)
                    state.session.release_number(folder, number)
                    continue
                if status == 'saved':
                    meta = metadata.page_meta(state.session.browser)
                    flagged = privacy.flags(meta.get('page_title'), metadata.page_text(state.session.browser))
                    if flagged:
                        message += '\nDo-not-show: the page mentions %s (on the project\'s list)' % ', '.join(flagged)
                break
            if status not in ('saved', 'broken'):
                state.session.release_number(folder, number)
            post = post_text.read(state.session.browser) if mode == 'post' else {}
            blocked = status == 'login_required' or (status == 'blocked' and failures.refused(message))
            message += post_text.reply(post)     # after the refusal is read: a caption may hold any words
        if status == 'broken':
            # shown, so the user sees what went wrong, but not reused or recorded as a source
            shown, part, total = imaging.parts(path, 1, scale=scale)
            raise Broken(['%s\nFile: %s\nURL: %s\nNot recorded in the manifest. Try again (a page that draws late can '
                          'come out blank), or mode="selector" for one part of the page.' % (message, path, final_url),
                          Image(data=shown, format='jpeg')])
        if blocked:
            raise state.session.needs_user(message)
        if status == 'not_found':
            why = None
            if post_lookup.possible(url, contains, date):
                found, why = post_lookup.find(url, contains, date)
                if found:       # its own page shows it logged out
                    path, said, final_url = shot(found, mode, selector, scale, None, None, theme, cookies, phone)
                    return path, said + ('\nFound through the signed-in X search (the profile page shows logged-out '
                                         'visitors only recent posts): captured from the post\'s own page, %s' % found), final_url
            raise ToolError(message.replace(browsing.capture_hint(), why or post_lookup.hint(url)))
        if status != 'saved':
            raise ToolError(message)
        state.session.remember(state.session.cache, key, (path, message, final_url))
        entry = {'type': 'screenshot', 'file': os.path.abspath(path), 'source_url': final_url, 'mode': mode,
                 'post_text': post.get('caption'),
                 'scale': scale, 'device': 'phone' if phone else 'desktop',
                 'license_hint': 'screenshot of a third-party page - check before use',
                 'do_not_show': flagged or None}
        entry.update((name, value) for name, value in meta.items() if value)
        state.session.add_to_manifest(entry)
    return state.session.cache[key]


def pair(desktop, phone):
    """The desktop and the phone capture of one page name each other in the manifest ('pair': the other's
    file), so an editor can take the phone one for tall shapes and the desktop one for wide ones."""
    def change(entries):
        for entry in entries:
            if entry.get('file') and os.path.abspath(entry['file']) == os.path.abspath(desktop):
                entry['pair'] = {'device': 'phone', 'file': os.path.abspath(phone)}
            elif entry.get('file') and os.path.abspath(entry['file']) == os.path.abspath(phone):
                entry['pair'] = {'device': 'desktop', 'file': os.path.abspath(desktop)}
        return entries
    state.session.change_manifest(change)
