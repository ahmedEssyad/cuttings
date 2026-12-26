"""Background jobs: run, follow, cancel, and a log that outlives the server."""

import json
import os
import threading
import time as _time

from mcp.server.mcpserver.exceptions import ToolError

from cuttings.mcp_server import config, state, transcripts


# ------------------------------------------------------------------ keeping things
class Job:
    """A download running in the background; job_status reads it, cancel_job stops it."""

    def __init__(self, ids, project, what=''):
        self.id = None
        self.what = what                # 'cross_check "..."': what to run again if it is lost
        self.ids = list(ids)
        self.project = project          # files go where the job started, even if Claude switches project
        self.state = 'running'          # running, done, cancelled, failed
        self.progress = 'starting'
        self.lines = []
        self.items = {}                 # id -> {'state', 'percent', 'note'} while it runs (downloads)
        self.started = _time.time()
        self.finished = None
        self.cancel = threading.Event()


def why_not(record):
    """Why a video was not saved, as fields: {'reason': 'too_large' | 'failed', and for too_large 'size_mb',
    'limit_mb', 'height', 'sizes': what it weighs at each height the site offers}; {} when nothing is known."""
    facts = record.get('not_saved') or {}
    return dict((key, facts[key]) for key in ('reason', 'size_mb', 'size_exact', 'limit_mb', 'height', 'sizes', 'part')
                if facts.get(key) is not None)


def data(job):
    """A job as data: its state and, for each of its items, {'id', 'state': waiting | running | saved |
    already saved | not saved | finished, 'percent', 'note': what it is doing or why not, 'file': the saved
    file, while it downloads 'size_mb' and 'seconds_left', and for one not saved the fields of why_not} - so each card can show its own progress."""
    items = []
    for item in job.ids:
        seen = job.items.get(item) or {}
        record = state.session.results.get(item) or {}
        line = next((l[len(str(item)) + 2:] for l in job.lines if l.startswith('%s: ' % item)), None)
        if line is not None:
            status = 'saved' if line.startswith('saved') else 'already saved' if 'not saved again' in line \
                else 'finished' if line.startswith('http') else 'not saved'
        elif seen.get('state') == 'finished':
            status = 'saved' if record.get('file') else 'finished'
        else:
            status = seen.get('state') or ('waiting' if job.state == 'running' else job.state)
        items.append(dict({'id': item, 'state': status,
                           'percent': 100 if status in ('saved', 'already saved') else seen.get('percent'),
                           'note': line or seen.get('note'), 'file': record.get('file') if status != 'not saved' else None},
                          **(why_not(record) if status == 'not saved' else dict(
                              (key, seen[key]) for key in ('size_mb', 'seconds_left')
                              if status == 'running' and seen.get(key) is not None))))
    return {'id': job.id, 'state': job.state, 'what': job.what, 'progress': job.progress, 'project': job.project,
            'seconds': round((job.finished or _time.time()) - job.started), 'items': items}


class Cancelled(Exception):
    pass


def _run_job(job, work, *arguments):
    """Run work(job, *arguments) in the background; it returns the job's result lines."""
    try:
        lines = work(job, *arguments)
        if lines is not None:
            job.lines = lines
        job.state = 'cancelled' if job.cancel.is_set() else 'done'
    except (Cancelled, InterruptedError):
        job.state = 'cancelled'
    except Exception as e:  # the job must end in a known state whatever happens
        job.lines.append('failed: %s' % str(e).strip().split('\n')[0])
        job.state = 'failed'
    finally:
        job.progress = job.state
        job.finished = _time.time()
        _log_job(job)


# Jobs live in this server's memory; an /mcp reconnect starts a new server. Each job is also written to
# <projects>/.jobs.json, so after a restart job_status can say what was lost (and give finished results).
JOBS_LOG = '.jobs.json'
JOB_LOG_KEEP = 100
JOB_LOG_LINES = 200
_job_log_lock = threading.Lock()


def _job_log_path():
    return os.path.join(state.session.projects, JOBS_LOG)


def read_job_log():
    try:
        with open(_job_log_path(), encoding='utf-8') as f:
            found = json.load(f)
        return [j for j in found if isinstance(j, dict) and j.get('id')] if isinstance(found, list) else []
    except (IOError, OSError, ValueError):
        return []


def _log_job(job):
    """Write the job's state to the log (never fails a job)."""
    entry = {'id': job.id, 'what': job.what, 'ids': job.ids[:50], 'project': job.project, 'state': job.state,
             'progress': job.progress, 'started': round(job.started), 'pid': os.getpid(),
             'finished': round(job.finished) if job.finished else None, 'lines': list(job.lines)[:JOB_LOG_LINES]}
    try:
        with _job_log_lock:
            entries = [j for j in read_job_log() if j['id'] != job.id] + [entry]
            os.makedirs(state.session.projects, exist_ok=True)
            transcripts.write_text(_job_log_path(), json.dumps(entries[-JOB_LOG_KEEP:], ensure_ascii=False) + '\n')
    except (IOError, OSError, TypeError, ValueError):
        pass


def _pid_alive(pid):
    try:
        os.kill(int(pid), 0)
        return True
    except (OSError, ValueError, TypeError):
        return False


def logged_job_text(entry):
    """A job of an earlier (or another) server, from the log."""
    what = entry.get('what') or '%d item(s)' % len(entry.get('ids') or [])
    if entry.get('state') == 'running':
        if _pid_alive(entry.get('pid')) and entry.get('pid') != os.getpid():
            return '%s  running in another session (server pid %s): %s - %s' % (
                entry['id'], entry.get('pid'), what, entry.get('progress'))
        return ('%s  LOST ON RESTART: the server restarted (e.g. an /mcp reconnect) while it ran - run it again: %s'
                % (entry['id'], what))
    when = _time.strftime('%d %b %H:%M', _time.localtime(entry.get('finished') or entry.get('started') or 0))
    return '%s  %s before the restart (%s): %s' % (entry['id'], entry.get('state'), when, what)


JOB_NAMES = {'_download_job': 'download', '_resolve_job': 'address lookup', '_transcribe_job': 'transcribe',
             '_cross_check': 'cross_check', '_refresh_job': 'refresh_manifest'}


def start_job(ids, work, *arguments, what=None):
    """A new background job (at most MAX_ACTIVE_JOBS running), started in the job pool. what: the call to
    make again if the job is lost (a server restart)."""
    active = [j for j in state.session.jobs.values() if j.state == 'running']
    if len(active) >= config.MAX_ACTIVE_JOBS:
        raise ToolError('%d background jobs are already running or waiting; wait for some to finish '
                        '(job_status) or stop one (cancel_job).' % len(active))
    job = Job(ids, state.session.project, what or '%s(%s)' % (JOB_NAMES.get(getattr(work, '__name__', ''), 'job'),
                                                     ', '.join(map(str, list(ids)[:6]))))
    with state.session.ids_lock:
        state.session.counters['job'] = state.session.counters.get('job', 0) + 1
        job.id = 'job-%s%d' % (state.session.tag, state.session.counters['job'])
        state.session.jobs[job.id] = job
        # forget the oldest finished jobs
        finished = [j for j in state.session.jobs.values() if j.state != 'running']
        for old in finished[:max(0, len(state.session.jobs) - config.KEEP_JOBS)]:
            state.session.jobs.pop(old.id, None)
    _log_job(job)
    state.session.job_pool.submit(_run_job, job, work, *arguments)
    return job
