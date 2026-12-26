"""The one session of this server process, and the call being served."""

import threading
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager

from cuttings.browser import google_lane
from cuttings.mcp_server import sessions


# The project of one call. One server serves every caller of a Claude session (subagents too), so a
# set_project by one would move the others' work: every tool that works in a project also takes
# project=..., which holds for that call only (and for the threads and jobs it starts).
current_call = threading.local()


class ProjectPool(ThreadPoolExecutor):
    """A thread pool whose tasks work in the project of the code that submitted them."""

    def submit(self, fn, *args, **kwargs):
        project = session.project

        def run():
            previous = getattr(current_call, 'project', None)
            current_call.project = project
            try:
                return fn(*args, **kwargs)
            finally:
                current_call.project = previous
        return super().submit(run)


@contextmanager
def paced(browser, turn):
    """While a lane turn runs: every Google page after the first that this browser loads (paging, the six
    searches of deep news) waits its turn and counts as a request."""
    if browser is None:
        yield
        return
    original, loaded = browser.get, [0]

    def get(url, *args, **kwargs):
        if google_lane.is_google(url):
            if loaded[0]:
                turn.next_page()
            loaded[0] += 1
        return original(url, *args, **kwargs)
    def other_page():        # a Google page loaded by the page itself (a form sent, not browser.get)
        if loaded[0]:
            turn.next_page()
        loaded[0] += 1
    browser.get, browser.other_google_page = get, other_page
    try:
        yield
    finally:
        browser.get = original
        del browser.other_google_page


session = sessions.Session()
