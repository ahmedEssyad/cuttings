"""JSON state files and locks shared by processes."""

import errno
import fcntl
import json
import os
import tempfile
import time


# ------------------------------------------------------------------ files shared between processes
def read_json(path, default=None):
    try:
        with open(path, encoding='utf-8') as f:
            found = json.load(f)
        return found if isinstance(found, dict) else (default if default is not None else {})
    except (IOError, OSError, ValueError):
        return default if default is not None else {}


def write_json(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    fd, temp = tempfile.mkstemp(prefix='.tmp-', dir=os.path.dirname(path))
    with os.fdopen(fd, 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False)
    os.replace(temp, path)


class FileLock(object):
    """An exclusive lock on a file, for every process and thread (each acquire opens its own descriptor,
    so two threads of one process exclude each other too). timeout None: wait; 0: try once."""

    def __init__(self, path, timeout=None):
        self.path, self.timeout, self.fd = path, timeout, None

    def acquire(self):
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        self.fd = os.open(self.path, os.O_RDWR | os.O_CREAT, 0o600)
        deadline = None if self.timeout is None else time.time() + self.timeout
        while True:
            try:
                fcntl.flock(self.fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                return True
            except OSError as e:
                if e.errno not in (errno.EAGAIN, errno.EACCES):
                    raise
            if deadline is not None and time.time() >= deadline:
                os.close(self.fd)
                self.fd = None
                return False
            time.sleep(0.05)

    def release(self):
        if self.fd is not None:
            fcntl.flock(self.fd, fcntl.LOCK_UN)
            os.close(self.fd)
            self.fd = None

    def __enter__(self):
        if not self.acquire():
            raise TimeoutError(self.path)
        return self

    def __exit__(self, *_):
        self.release()


def pid_alive(pid):
    """True for a running process. A child of ours that has ended (a zombie until reaped: the keeper is
    started by a session) is reaped here and counts as gone."""
    try:
        pid = int(pid)
        try:
            if os.waitpid(pid, os.WNOHANG)[0] == pid:
                return False
        except ChildProcessError:
            pass   # not our child
        os.kill(pid, 0)
        return True
    except (OSError, TypeError, ValueError):
        return False
