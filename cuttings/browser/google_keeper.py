"""The keeper: a small process next to the Google Chrome that runs its egress guard (the
session that started Chrome may end first) and closes Chrome when idle."""

import os
import signal
import subprocess
import sys
import time

from cuttings.browser import google_chrome, google_lane, mac_chrome, shared_files


MODULE = 'cuttings.browser.google_keeper'       # the keeper module (imported, not run with -m)
LAUNCH = 'from cuttings.browser.google_keeper import main; main()'


def keeper_command(executable, args):
    """How to start the keeper: import the module and call main(), passing args after -c as its argv. An
    import works whether the package is .py files or one compiled .so; `python -m` cannot run a submodule of
    a compiled package (so a closed build would fail to start the Google browser)."""
    return [executable, '-c', LAUNCH] + list(args)


def start_problem(folder, timeout=20):
    """Why this server cannot start the keeper, or None when it can: the same Python, in the same folder,
    loads the module the real start runs - nothing is started. (A server that kept running while the
    package was replaced under it starts a module that is no longer there: every Google search then fails,
    and only a start shows it.)"""
    try:
        tried = subprocess.run([sys.executable, '-c', 'import ' + MODULE], cwd=folder, stdin=subprocess.DEVNULL,
                               stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, timeout=timeout)
    except (OSError, subprocess.SubprocessError) as e:
        return str(e) or e.__class__.__name__
    said = [line for line in tried.stderr.decode('utf-8', 'replace').splitlines() if line.strip()]
    return None if tried.returncode == 0 else (said[-1].strip() if said else 'it ended with code %d' % tried.returncode)


def last_said(home):
    """The last line of the keeper's log: what it said when it did not start."""
    try:
        with open(os.path.join(home, 'keeper.log'), encoding='utf-8', errors='replace') as f:
            said = [line.strip() for line in f.read()[-4000:].splitlines() if line.strip()]
    except OSError:
        return ''
    return said[-1][:300] if said else ''


def remove(path):
    try:
        os.remove(path)
    except OSError:
        pass


# ------------------------------------------------------------------ the keeper process
def keep(home, idle, upstream=None, allow_private=False):
    """Runs the Google browser's egress guard while its Chrome lives; closes Chrome after idle seconds
    unused (never while a request runs in the lane or a CAPTCHA waits for the user)."""
    from cuttings.browser.egress_guard import EgressGuard
    guard = EgressGuard(allow_private=allow_private, upstream=upstream)
    address = guard.start()
    browser = google_chrome.GoogleBrowser(google_lane.GoogleLane(home), home)
    shared_files.write_json(browser.guard_path, {'address': address, 'keeper': os.getpid()})
    started = time.time()
    try:
        while True:
            time.sleep(google_lane.KEEP_CHECK)
            state = browser.state()
            if state.get('keeper') != os.getpid():
                if time.time() - started > 90:
                    return  # its Chrome never came, or another keeper took over
                continue
            pid = state.get('pid')
            if not shared_files.pid_alive(pid):   # the user quit it, or it crashed
                with shared_files.FileLock(browser.host_lock, 30):
                    if browser.state().get('keeper') == os.getpid():
                        remove(browser.state_path)
                return
            unused = time.time() - max(state.get('last_used') or 0, state.get('started') or 0)
            if unused < idle or state.get('pinned') or browser.lane.captcha_waiting():
                continue
            lane = shared_files.FileLock(browser.lane.lock_path, 0)
            if not lane.acquire():
                continue   # a request is running
            try:
                with shared_files.FileLock(browser.host_lock, 30):
                    mac_chrome.terminate(pid)
                    if browser.state().get('keeper') == os.getpid():
                        remove(browser.state_path)
            finally:
                lane.release()
            return
    finally:
        guard.stop()


def main(argv=None):
    import argparse
    parser = argparse.ArgumentParser(prog='google_browser')
    parser.add_argument('command', choices=['keep'])
    parser.add_argument('--home', default=google_lane.HOME)
    parser.add_argument('--idle', type=float, default=google_lane.IDLE)
    parser.add_argument('--upstream')
    parser.add_argument('--allow-private', action='store_true')
    args = parser.parse_args(argv)
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    keep(args.home, args.idle, args.upstream, args.allow_private)


if __name__ == '__main__':
    main()
