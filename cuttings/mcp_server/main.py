"""Starting and stopping the server."""

import atexit
import os
import signal
import threading

from cuttings.browser import chrome_profile
from cuttings.mcp_server import accounts_browsers, app, config, safety, state
# importing the tools package registers every tool
from cuttings.mcp_server import tools  # noqa: F401
from cuttings.mcp_server.tools import health


def _shutdown(*_):
    for job in state.session.jobs.values():
        job.cancel.set()
    state.session.close_browser()
    state.session.close_parked()
    if state.session.google is not None:
        state.session.google.detach()   # it keeps running for the other sessions; its keeper closes it when idle
    accounts_browsers.detach_all()       # the signed-in sites' Chromes, likewise
    state.session.drop_profile_copy()
    if state.session.guard is not None:
        state.session.guard.stop()
    state.session.clean_cache(max_age=0)


def _close_orphans():
    """Close Chromes of this tool left behind by a server that was killed (their chromedriver is gone too),
    so they stop holding the profile. Only Chromes started on profiles under ~/.cuttings."""
    closed = []
    root = os.path.dirname(state.session.chrome_profile)
    google_profile = os.path.abspath(state.session.google.profile) if state.session.google is not None else None
    for pid, profile in chrome_profile.orphans(root):
        if profile == google_profile:
            continue   # the Google browser is started without a parent on purpose; its keeper looks after it
        try:
            os.kill(pid, signal.SIGTERM)
            closed.append((pid, profile))
        except OSError:
            pass
    return closed


def _watch(parent, stop, check=config.IDLE_CHECK):
    """Background: close Chrome when it has been idle, and end the server when the session that started it is
    gone (Claude Code killed or crashed: no SIGTERM, no end of input, and Chrome would stay for days)."""
    while not stop.wait(check):
        if os.getppid() != parent:
            _shutdown()
            os._exit(0)
        try:
            state.session.close_if_idle()
        except Exception:
            pass


def main():
    # Claude Code may stop the server with SIGTERM (or SIGHUP when its terminal closes): close Chrome then,
    # instead of leaving it running
    atexit.register(_shutdown)
    signal.signal(signal.SIGTERM, lambda *_: (_shutdown(), os._exit(0)))
    if hasattr(signal, 'SIGHUP'):
        signal.signal(signal.SIGHUP, lambda *_: (_shutdown(), os._exit(0)))
    threading.Thread(target=_watch, args=(os.getppid(), threading.Event()), daemon=True,
                     name='chrome-watch').start()
    state.session.orphans_closed = _close_orphans()
    state.session.images.url_guard = safety.url_problem  # image downloads, redirects included: clear early errors
    state.session.start_guard()                   # and the check when connecting, for everything
    if os.environ.get('CUTTINGS_HEALTH_AT_START', '1') != '0':  # a quick health check, ready for session_status
        threading.Thread(target=lambda: health.run_health(False), daemon=True, name='cuttings-health-start').start()
    try:
        app.server.run()
    finally:
        _shutdown()


if __name__ == '__main__':
    main()
