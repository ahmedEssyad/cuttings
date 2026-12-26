"""job_status, cancel_job."""

import os
import time as _time

from mcp.server.mcpserver.exceptions import ToolError

from cuttings.mcp_server import app, jobs, state


@app.server.tool(structured_output=False)
def job_status(job: str | None = None) -> str:
    """Progress of a background download, transcription or address lookup (job-...), or of all jobs when no job is given: running, done,
    cancelled or failed, what it is doing now (e.g. 'vid-kq2: 45% of 120 MB'), and the saved files. The reply
    also carries it as data: each item's state, percentage and saved file (for a progress bar per item)."""
    if job is None:
        app.data('job_status', jobs=[jobs.data(j) for j in state.session.jobs.values()])
        lines = ['%s  %s  %s  (%d items, %ds)' % (j.id, j.state, j.progress, len(j.ids),
                                                (j.finished or _time.time()) - j.started)
                 for j in state.session.jobs.values()]
        day_ago = _time.time() - 86400
        earlier = [e for e in jobs.read_job_log() if e['id'] not in state.session.jobs and e.get('pid') != os.getpid()
                   and ((e.get('finished') or e.get('started') or 0) > day_ago)
                   and (e.get('state') == 'running' or e.get('project') == state.session.project)]
        if earlier:
            lines.append('Jobs of an earlier server (the last 24 h):' if lines else
                         'No jobs in this server. Jobs of an earlier server (the last 24 h):')
            lines += ['  ' + jobs.logged_job_text(e) for e in earlier[-20:]]
        return '\n'.join(lines) or 'No background jobs.'
    found = state.session.jobs.get(job)
    if found is None:
        logged = [e for e in jobs.read_job_log() if e['id'] == job]
        if not logged:
            raise ToolError('Unknown job %s.' % job)
        return '\n'.join([jobs.logged_job_text(logged[-1])] + (logged[-1].get('lines') or []
                                                           if logged[-1].get('state') != 'running' else []))
    app.data('job_status', jobs=[jobs.data(found)])
    lines = ['%s: %s - %s (%ds)' % (found.id, found.state, found.progress,
                                    (found.finished or _time.time()) - found.started)]
    return '\n'.join(lines + found.lines)


@app.server.tool(structured_output=False)
def cancel_job(job: str) -> str:
    """Stop a background download or transcription. The video being downloaded (or the transcription)
    stops too; files already saved stay."""
    found = state.session.jobs.get(job)
    if found is None:
        logged = [e for e in jobs.read_job_log() if e['id'] == job]
        if logged:
            return jobs.logged_job_text(logged[-1]) + ' (nothing to stop in this server)'
        raise ToolError('Unknown job %s.' % job)
    if found.state != 'running':
        return '%s already %s.' % (found.id, found.state)
    found.cancel.set()
    return 'Stopping %s; job_status(%r) shows when it has stopped.' % (found.id, found.id)
