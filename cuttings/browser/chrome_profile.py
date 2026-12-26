"""The Chrome profile when several sessions run the tool at once.

Chrome lets one Chrome at a time use a profile folder: it writes a SingletonLock link ('host-pid') in it, and a
second Chrome started on the same folder exits at once (chromedriver: "session not created: Chrome instance
exited"). So a session that finds the shared profile in use by another session's Chrome starts on a copy of it
instead: the logins, cookies and solved checks of the shared profile at that moment, without its caches.
"""

import errno
import os
import shutil
import socket

# Not copied: caches and files only the running Chrome uses (the shared profile is 400+ MB, nearly all caches)
SKIP_NAMES = {'SingletonLock', 'SingletonCookie', 'SingletonSocket', 'RunningChromeVersion', 'lockfile',
              'Cache', 'Code Cache', 'GPUCache', 'GrShaderCache', 'ShaderCache', 'GraphiteDawnCache',
              'DawnGraphiteCache', 'DawnWebGPUCache', 'GPUPersistentCache', 'CacheStorage', 'ScriptCache',
              'component_crx_cache', 'Crashpad', 'BrowserMetrics', 'OptGuidePredictionModels',
              'OnDeviceHeadSuggestModel', 'Shared Dictionary', 'blob_storage', 'Service Worker',
              'optimization_guide_model_store', 'WasmTtsEngine', 'CertificateRevocation', 'ActorSafetyLists'}
SKIP_SUFFIXES = ('.pma', '.tmp')


def lock_owner(profile):
    """(host, pid) of the Chrome holding the profile, or None when it is free (no lock, or a lock left by a
    Chrome that is no longer running on this computer: Chrome itself takes those over)."""
    try:
        target = os.readlink(os.path.join(profile, 'SingletonLock'))
    except OSError:
        return None
    host, _, pid = target.rpartition('-')
    if not pid.isdigit():
        return None
    pid = int(pid)
    if host and host != socket.gethostname():
        return (host, pid)   # another computer (a shared folder): cannot check, so in use
    return (host, pid) if pid_alive(pid) else None


def pid_alive(pid):
    try:
        os.kill(pid, 0)
    except OSError as e:
        return e.errno == errno.EPERM
    return True


def _skip(folder, names):
    return [n for n in names if n in SKIP_NAMES or n.endswith(SKIP_SUFFIXES)]


def copy_profile(source, destination):
    """Copy a profile without its caches and locks. The copy holds cookies: only its owner can read it."""
    if os.path.exists(destination):
        shutil.rmtree(destination, ignore_errors=True)
    os.makedirs(os.path.dirname(destination), mode=0o700, exist_ok=True)
    if os.path.isdir(source):
        # a file can change or vanish while the other Chrome runs: copy what can be copied
        try:
            shutil.copytree(source, destination, ignore=_skip, symlinks=True)
        except shutil.Error:
            pass
    os.makedirs(destination, exist_ok=True)
    os.chmod(destination, 0o700)
    return destination


def copies_folder(profile):
    """Where this profile's session copies go: next to it (~/.cuttings/session-profiles)."""
    return os.path.join(os.path.dirname(os.path.abspath(profile)), 'session-profiles')


def remove_stale_copies(folder):
    """Delete copies left by sessions that ended without cleaning up (named after their server's pid)."""
    removed = []
    try:
        names = os.listdir(folder)
    except OSError:
        return removed
    for name in names:
        path = os.path.join(folder, name)
        pid = name.split('-')[0]     # '<pid>' or '<pid>-b' (a second copy while a check holds the first)
        if pid.isdigit() and not pid_alive(int(pid)) and lock_owner(path) is None:
            shutil.rmtree(path, ignore_errors=True)
            removed.append(name)
    return removed


def in_use_message(profile, owner):
    host, pid = owner
    where = 'Chrome process %d' % pid if not host or host == socket.gethostname() else \
        'Chrome process %d on %s' % (pid, host)
    return 'the Chrome profile %s is in use by another session (%s)' % (profile, where)


def orphans(root):
    """Chrome processes of this tool (a profile folder under root) whose chromedriver and server are gone
    (their parent is launchd, pid 1): left behind by a server that was killed. [(pid, profile)]"""
    import subprocess
    try:
        listing = subprocess.run(['ps', '-axo', 'pid=,ppid=,command='], capture_output=True, text=True,
                                 timeout=10).stdout
    except (OSError, subprocess.SubprocessError):
        return []
    root = os.path.abspath(root).rstrip(os.sep) + os.sep
    found = []
    for line in listing.splitlines():
        parts = line.strip().split(None, 2)
        if len(parts) < 3 or not parts[0].isdigit() or parts[1] != '1':
            continue
        command = parts[2]
        match = __import__('re').search(r'--user-data-dir=(\S+)', command)
        if not match or '--type=' in command or 'Helper' in command.split(' --')[0]:
            continue  # only Chrome's main process (its helpers end with it)
        profile = os.path.abspath(match.group(1))
        if (profile + os.sep).startswith(root) and '--remote-debugging-port' in command:
            found.append((int(parts[0]), profile))
    return found
