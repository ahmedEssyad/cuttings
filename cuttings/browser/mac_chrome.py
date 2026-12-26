"""The installed Google Chrome app on macOS: hiding it by pid, its preferences, its processes."""

import hashlib
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time

from cuttings.browser import shared_files


# ------------------------------------------------------------------ the window helper (macOS)
WINDOW_SWIFT = r'''
import AppKit
// cuttings-window <pid> hide|unhide|activate|state: one app by its process id (no Accessibility permission)
let args = CommandLine.arguments
guard args.count == 3, let pid = Int32(args[1]), let app = NSRunningApplication(processIdentifier: pid) else {
    print("none"); exit(2)
}
switch args[2] {
case "hide": _ = app.hide()
case "unhide": _ = app.unhide()
case "activate": _ = app.unhide(); _ = app.activate(options: [.activateAllWindows])
default: break
}
RunLoop.current.run(until: Date().addingTimeInterval(0.2))
print("hidden=\(app.isHidden) active=\(app.isActive)")
'''


def window_helper(folder=None):
    """The compiled helper (swiftc, once; rebuilt when its source changes), or None without swiftc."""
    folder = folder or os.path.expanduser('~/.cuttings/bin')
    binary = os.path.join(folder, 'cuttings-window-' + hashlib.sha256(WINDOW_SWIFT.encode()).hexdigest()[:12])
    if os.path.isfile(binary) and os.access(binary, os.X_OK):
        return binary
    swiftc = shutil.which('swiftc')
    if not swiftc:
        return None
    os.makedirs(folder, exist_ok=True)
    work = tempfile.mkdtemp(prefix='cuttings-window-')
    try:
        source = os.path.join(work, 'window.swift')
        with open(source, 'w', encoding='utf-8') as f:
            f.write(WINDOW_SWIFT)
        done = subprocess.run([swiftc, '-O', source, '-o', os.path.join(work, 'cuttings-window')], capture_output=True,
                              text=True, timeout=300, stdin=subprocess.DEVNULL)
        if done.returncode != 0:
            return None
        os.replace(os.path.join(work, 'cuttings-window'), binary)
    finally:
        shutil.rmtree(work, ignore_errors=True)
    return binary


def chrome_app():
    """Path of Google Chrome.app, or None."""
    for path in ('/Applications/Google Chrome.app', os.path.expanduser('~/Applications/Google Chrome.app')):
        if os.path.isdir(path):
            return path
    return None


def available():
    """Why the Google browser cannot be used here, or None when it can (macOS with Chrome and swiftc)."""
    if os.environ.get('CUTTINGS_GOOGLE_BROWSER', '1').strip() == '0':
        return 'switched off (CUTTINGS_GOOGLE_BROWSER=0)'
    if sys.platform != 'darwin':
        return 'only on macOS so far'
    if chrome_app() is None:
        return 'Google Chrome.app not found'
    if not shutil.which('swiftc') and not os.path.isdir(os.path.expanduser('~/.cuttings/bin')):
        return 'needs the Xcode command line tools (swiftc) to hide its window'
    return None


def write_prefs(profile, accept_language=None):
    """Settings chromedriver used to write, now set in the profile before Chrome starts: WebRTC only through
    the proxy, no "restore pages?" bubble, a new tab page at start, no password prompts."""
    path = os.path.join(profile, 'Default', 'Preferences')
    prefs = shared_files.read_json(path)
    prefs.setdefault('webrtc', {}).update({'ip_handling_policy': 'disable_non_proxied_udp',
                                           'multiple_routes_enabled': False, 'nonproxied_udp_enabled': False})
    prefs.setdefault('profile', {}).update({'exit_type': 'Normal', 'exited_cleanly': True,
                                            'password_manager_enabled': False})
    prefs['credentials_enable_service'] = False
    prefs.setdefault('session', {})['restore_on_startup'] = 5
    prefs.setdefault('browser', {})['has_seen_welcome_page'] = True
    if accept_language:
        prefs.setdefault('intl', {})['accept_languages'] = accept_language
    shared_files.write_json(path, prefs)


def profile_pid(profile):
    """Chrome's main process on this profile, or None."""
    try:
        listing = subprocess.run(['ps', '-axo', 'pid=,command='], capture_output=True, text=True, timeout=10).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    for line in listing.splitlines():
        parts = line.strip().split(None, 1)
        if len(parts) == 2 and '--user-data-dir=' + profile + ' ' in parts[1] + ' ' and '--type=' not in parts[1] \
                and 'Helper' not in parts[1].split(' --')[0]:
            return int(parts[0])
    return None


def port_answers(port, timeout=2):
    import urllib.request
    try:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open('http://127.0.0.1:%s/json/version' % port, None, timeout) as response:
            return response.status == 200
    except Exception:
        return False


def terminate(pid, wait=10):
    """SIGTERM (Chrome saves its cookies and closes), SIGKILL after wait seconds."""
    try:
        os.kill(pid, signal.SIGTERM)
    except OSError:
        return
    deadline = time.time() + wait
    while time.time() < deadline and shared_files.pid_alive(pid):
        time.sleep(0.2)
    if shared_files.pid_alive(pid):
        try:
            os.kill(pid, signal.SIGKILL)
        except OSError:
            pass
