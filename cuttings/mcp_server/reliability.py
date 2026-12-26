"""Which capabilities work right now, and why not: so an agent plans around a dead one instead of finding
out in the middle of a task. Each check is a function returning (status, detail); status is 'ok',
'degraded' (works with a limit) or 'down'. Checks run in parallel, each with a time limit."""

import time
from concurrent.futures import ThreadPoolExecutor, wait

ORDER = {'down': 0, 'degraded': 1, 'ok': 2}


class Check(object):

    def __init__(self, name, affects, run, deep=False):
        self.name, self.affects, self.run, self.deep = name, affects, run, deep


def run_checks(checks, deep=False, timeout=25):
    """[{'name', 'status', 'detail', 'affects', 'seconds'}] in the order given. A check that raises is
    'down' with the error; one that takes longer than timeout is 'down' ('no answer in N s')."""
    chosen = [c for c in checks if deep or not c.deep]
    pool = ThreadPoolExecutor(max_workers=max(1, len(chosen)), thread_name_prefix='cuttings-health')
    started = time.time()

    def one(check):
        begun = time.time()
        try:
            status, detail = check.run()
        except Exception as e:
            status, detail = 'down', str(e).strip().split('\n')[0][:300] or e.__class__.__name__
        return status, detail, time.time() - begun

    futures = [(c, pool.submit(one, c)) for c in chosen]
    wait([f for _, f in futures], timeout=timeout)
    results = []
    for check, future in futures:
        if future.done():
            status, detail, seconds = future.result()
        else:
            status, detail, seconds = 'down', 'no answer in %d s' % timeout, time.time() - started
        results.append({'name': check.name, 'status': status, 'detail': detail, 'affects': check.affects,
                        'seconds': round(seconds, 1)})
    pool.shutdown(wait=False, cancel_futures=True)
    return results


def report(results, when=None):
    """Text for Claude: what is down first, then what is limited, then what works."""
    lines = []
    if when:
        lines.append('Health check %s:' % when)
    for status, title in (('down', 'NOT WORKING'), ('degraded', 'Limited'), ('ok', 'Working')):
        group = [r for r in results if r['status'] == status]
        if not group:
            continue
        lines.append('%s:' % title)
        for r in group:
            lines.append('  %-22s %s%s' % (r['name'], r['detail'], '' if status == 'ok' else
                                           '  -> affects: %s' % r['affects']))
    down = [r['name'] for r in results if r['status'] == 'down']
    limited = [r['name'] for r in results if r['status'] == 'degraded']
    lines.append('Plan around: %s.' % ', '.join(down) if down else
                 'Nothing is down; limited: %s.' % ', '.join(limited) if limited else 'Everything checked works.')
    return '\n'.join(lines)


def short(results):
    """One line for session_status: 'Google ok, Commons ok, ..., transcribe down'."""
    return ', '.join('%s %s' % (r['name'], r['status']) for r in sorted(results, key=lambda r: ORDER[r['status']]))
