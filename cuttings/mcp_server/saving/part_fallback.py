"""When a part of a video cannot be fetched alone: stop the hung fetch, take the whole video, cut the part.

Fetching a part makes ffmpeg look for it inside the site's stream; on some long videos at large sizes it waits
there and never gets a byte (a 33-minute podcast at 2160p: 8 minutes, nothing; the whole video took 21 s)."""

import os
import signal
import subprocess
import time

from cuttings.mcp_server import formatting, sandbox, state
from cuttings.mcp_server.saving import cookies, tracking, video_limits


def stop_fetch(folder):
    """Stop the ffmpeg processes writing into folder (a part being fetched). Returns how many were stopped."""
    try:
        listed = subprocess.run(['ps', '-axo', 'pid=,ppid=,command='], capture_output=True, text=True, timeout=10).stdout
    except (OSError, subprocess.SubprocessError):
        return 0
    mine, found = os.getpid(), []
    for line in listed.splitlines():
        fields = line.strip().split(None, 2)
        if len(fields) == 3 and 'ffmpeg' in fields[2] and folder in fields[2] and int(fields[1]) == mine:
            found.append(int(fields[0]))
    for pid in found:
        _end(pid)
    return len(found)


def _end(pid):
    try:
        os.kill(pid, signal.SIGTERM)
        for _ in range(20):
            time.sleep(0.1)
            os.kill(pid, 0)
        os.kill(pid, signal.SIGKILL)
    except OSError:     # gone
        pass


def clear(folder):
    """Remove what the stopped fetch left in its folder."""
    for name in os.listdir(folder):
        try:
            os.remove(os.path.join(folder, name))
        except OSError:
            pass


def keyframe_before(path, at):
    """The time of the last keyframe at or before `at` seconds in the video's picture (a cut without re-encoding
    starts there), else `at`."""
    try:
        result = sandbox.run_media('ffprobe', ['-select_streams', 'v:0', '-skip_frame', 'nokey', '-show_entries',
                                               'frame=pts_time,best_effort_timestamp_time', '-of', 'csv=p=0',
                                               '-read_intervals', '%.3f%%%.3f' % (max(0.0, at - 30), at + 0.05),
                                               'file:' + path], timeout=60)
    except (OSError, subprocess.SubprocessError):
        return at
    times = []
    for line in (result.stdout or '').splitlines():
        for value in line.split(','):
            try:
                times.append(float(value))
                break
            except ValueError:
                continue
    earlier = [t for t in times if t <= at + 0.001]
    return max(earlier) if earlier else at


def cut(whole, part, seconds=None):
    """Cut part (start, end) out of the downloaded whole video, as it is (no re-encoding): it starts at the
    keyframe at or before the start asked. Returns (the new file's path next to it, named like a fetched part,
    the time in the video where it starts); the whole file is removed."""
    start, end = keyframe_before(whole, float(part[0] or 0)), part[1]
    stem, extension = os.path.splitext(whole)
    out = '%s (%s-%s)%s' % (stem, minutes(part[0] or 0), minutes(end) if end is not None else 'end', extension)
    arguments = ['-y', '-ss', '%.3f' % start, '-i', 'file:' + whole]
    if end is not None:
        arguments += ['-t', '%.3f' % (float(end) - start)]
    arguments += ['-map', '0', '-c', 'copy', '-avoid_negative_ts', 'make_zero', '-movflags', '+faststart', 'file:' + out]
    result = sandbox.run_media('ffmpeg', arguments, timeout=max(120, (seconds or 0) / 10))
    if result.returncode != 0 or not os.path.isfile(out) or os.path.getsize(out) < 1000:
        raise RuntimeError('the part could not be cut from the whole video (%s)'
                           % ((result.stderr or '').strip().split('\n')[-1][:160] or 'ffmpeg failed'))
    os.remove(whole)
    return out, start


def minutes(seconds):
    """'13m15' for 795 s (as the names of fetched parts)."""
    seconds = int(float(seconds))
    return '%dm%02d' % (seconds // 60, seconds % 60)


def fetch(videos, url, incoming, height, title, limit, job, item, show, expected, record, part):
    """(status, message, path, how) of one download into incoming: the whole video, or its part. A part that
    gets no data for tracking.STALL_SECONDS is stopped; the whole video is then fetched (within the size limit,
    watched like any download) and the part cut from it - how says so ('' when the part came alone)."""
    def get(asked):
        return videos.download_video(
            url, incoming, 0, height, state.session.download_proxy(), title, max_filesize=limit * 1024 * 1024,
            progress_hook=tracking.video_progress(job, item, show, expected) if job is not None else None,
            cookie_provider=cookies.provider_for(url),
            part=asked, before=video_limits.check(item, record, limit, asked, expected))
    if not part:
        return get(None) + ('',)
    watch = tracking.PartWatch(incoming, expected, item, show, stop=lambda: stop_fetch(incoming),
                               cancel=job.cancel if job is not None else None)
    with watch:
        status, message, path = get(part)
    if not watch.stalled or (job is not None and job.cancel.is_set()):
        return status, message, path, ''
    clear(incoming)
    expected.clear()
    record.pop('not_saved', None)
    show('%s: the part did not come alone: fetching the whole video to cut it from' % item)
    status, message, path = get(None)
    if status != 'success':
        return status, message + ' (the part alone got no data for %d s first)' % tracking.STALL_SECONDS, path, ''
    show('%s: cutting the part from the whole video' % item)
    try:
        path, start = cut(path, part, expected.get('seconds'))
    except RuntimeError as e:
        return 'fail', 'Could not download %s: %s' % (url, e), None, ''
    expected['cut_start'] = start
    moved = (' - it starts at the keyframe at %s, %.1f s before the time asked' % (formatting.clock_tenths(start), part[0] - start)
             if part[0] and part[0] - start > 0.05 else '')
    return status, message, path, ('the part alone got no data for %d s, so the whole video was fetched and the part '
                                   'cut from it, as it is (no re-encoding)%s' % (tracking.STALL_SECONDS, moved))
