"""Which version this server runs, and whether a newer one was installed since it started.

A client connected before an update keeps the old server: it never sees the new tools until it reconnects."""
import os
import time

STARTED = time.time()


def installed_version():
    try:
        from importlib.metadata import version
        return version('cuttings')
    except Exception:
        return 'unknown'


RUNNING = installed_version()


def changed_since_start(root=None, started=None):
    """The time the package's code last changed on disk when that is after this server started, else None."""
    root = root or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    newest = 0
    for folder, _, names in os.walk(root):
        for name in names:
            if name.endswith('.py'):
                try:
                    newest = max(newest, os.path.getmtime(os.path.join(folder, name)))
                except OSError:
                    pass
    return newest if newest > (started or STARTED) + 1 else None


def stale():
    """What to tell a caller when this server runs older code than what is on disk, else ''. Such a server
    misses new tools, and what it starts or loads late comes from the new code and may not fit the old."""
    changed, now = changed_since_start(), installed_version()
    if not changed:
        return ''
    return ('this connection was started on %s and still runs that code%s; the tool was updated on %s%s. Reconnect '
            'the MCP server (/mcp, or restart the app) to run the installed version'
            % (time.strftime('%d %b %H:%M', time.localtime(STARTED)), ' (%s)' % RUNNING if RUNNING != 'unknown' else '',
               time.strftime('%d %b %H:%M', time.localtime(changed)), ' to %s' % now if now != RUNNING else ''))


def line():
    """The session_status line: the version, and what to do when the code was updated under this server."""
    changed, now = changed_since_start(), installed_version()
    text = 'Tool version: %s (this connection started %s)' % (RUNNING, time.strftime('%d %b %H:%M', time.localtime(STARTED)))
    if changed:
        text += (' - UPDATED on disk at %s%s: this connection still runs the older code and does not see new '
                 'tools. Reconnect the MCP server (/mcp) to get them.'
                 % (time.strftime('%d %b %H:%M', time.localtime(changed)), ' to %s' % now if now != RUNNING else ''))
    return text
