"""Progress of video downloads, and what a failed download leaves behind."""

import os
import re
import threading
import time

from cuttings.mcp_server import jobs


def time_left(seconds):
    """'about 40 s left', 'about 3 min left'."""
    return 'about %d s left' % max(5, round(seconds / 5.0) * 5) if seconds < 90 else 'about %d min left' % round(seconds / 60.0)


def megabytes(size):
    """'786 MB', '2.2 MB'."""
    return ('%.0f MB' if size >= 10e6 else '%.1f MB') % (size / 1e6)


def note(item, done, whole, started):
    """('vid-1: 31% of 786 MB, about 2 min left', its facts {'size_mb', 'seconds_left'}): how far a download
    is. The time left comes from its own speed so far, once that is known (3 s in)."""
    passed = time.time() - started
    # not from the first bytes (a file's opening lines say nothing about the speed), and never a wild figure
    left = (whole - done) * passed / done if passed >= 3 and whole > done >= 0.03 * whole else None
    left = left if left is not None and left < 6 * 3600 else None
    return ('%s: %d%% of %s%s' % (item, min(99, 100 * done / whole), megabytes(whole),
                                 ', ' + time_left(left) if left is not None else ''),
            {'size_mb': round(whole / 1e6, 1), 'seconds_left': round(left) if left is not None else None})


def video_progress(job, item, report=None, expected=None):
    """yt-dlp progress hook: shows the share done, the size and the time left in job_status (through
    report(text, **facts) when several downloads run at once); stops the download when cancelled. expected
    {'bytes', 'streams'}: what the whole download weighs (picture and sound are fetched one after the
    other): the note then counts both, not only the file being fetched."""
    fetched, started = {}, time.time()        # file being fetched -> bytes so far

    def show(text, **facts):
        if report is not None:
            report(text, **facts)
        else:
            job.progress = text

    def hook(info):
        if job.cancel.is_set():
            raise jobs.Cancelled('cancelled')
        whole = (expected or {}).get('bytes')
        fetched[info.get('filename')] = info.get('downloaded_bytes') or info.get('total_bytes') or 0
        streams_left = whole and len(fetched) < (expected.get('streams') or 1)
        if info.get('status') == 'downloading' or (info.get('status') == 'finished' and streams_left):
            total = whole or info.get('total_bytes') or info.get('total_bytes_estimate')
            done = sum(fetched.values()) if whole else info.get('downloaded_bytes') or 0
            if total:
                text, facts = note(item, done, total, started)
                show(text, **facts)
            else:
                show('%s: %.0f MB so far' % (item, done / 1e6))
        elif info.get('status') == 'finished':
            show('%s: downloaded, finishing (joining video and audio)' % item)
    return hook


STALL_SECONDS = 60     # a part that gets no byte for this long is not coming (seen: 8 min at 2160p, nothing)


class PartWatch(object):
    """While a part of a video is fetched (ffmpeg does it and reports nothing): the files growing in its
    folder against the size expected, shown like any download; cancel (an Event) set stops it. When nothing arrives for STALL_SECONDS
    (finding the part in a long stream can hang), stop() is called once - it stops the fetch - and
    `stalled` says so."""

    def __init__(self, folder, expected, item, show, every=1.0, stop=None, stall=None, cancel=None):
        self.folder, self.expected, self.item, self.show, self.every = folder, expected, item, show, every
        self.cancel, self.cancelled = cancel, False     # cancel_job stops the fetch too (ffmpeg reports nothing)
        self.stop, self.thread, self.stopper = threading.Event(), None, stop
        self.stall = STALL_SECONDS if stall is None else stall
        self.stalled, self.last_size, self.last_change = False, 0, None

    def fetched(self):
        try:
            return sum(os.path.getsize(os.path.join(self.folder, name)) for name in os.listdir(self.folder))
        except OSError:
            return 0

    def look(self, started):
        whole, done = self.expected.get('bytes'), self.fetched()
        now = time.time()
        if self.stalled:            # said once; the fetch is being stopped
            return
        if self.cancel is not None and self.cancel.is_set() and not self.cancelled:
            self.cancelled = True
            if self.stopper is not None:
                self.stopper()
            return
        if done != self.last_size or self.last_change is None:
            self.last_size, self.last_change = done, now
        if whole and not self.stalled and now - self.last_change >= self.stall:
            self.stalled = True
            self.show('%s: no data for %d s while %s: stopping it, the whole video is fetched instead and the part '
                      'cut from it' % (self.item, self.stall, 'finding the part' if not done else 'fetching the part'),
                      stalled=True)
            if self.stopper is not None:
                self.stopper()
            return
        if whole and done:
            text, facts = note(self.item, min(done, whole), whole, started)
            self.show(text, **facts)
        elif whole:
            waited = int(now - started)
            self.show('%s: finding the part in the video (about %s to fetch), %d s so far - after %d s without data the '
                      'whole video is fetched instead' % (self.item, megabytes(whole), waited, self.stall),
                      size_mb=round(whole / 1e6, 1))

    def _run(self):
        started = time.time()
        self.last_change = started      # the wait for the first byte counts from the start
        while not self.stop.wait(self.every):
            self.look(started)

    def __enter__(self):
        self.thread = threading.Thread(target=self._run, name='cuttings-part', daemon=True)
        self.thread.start()
        return self

    def __exit__(self, *error):
        self.stop.set()
        self.thread.join(2)


class Progress(object):
    """What a download job is doing when several items run at once: '12 of 40 done; vid-a: 45% of 120 MB; ...'."""

    def __init__(self, job, total, done=0):
        self.job, self.total, self.done, self.active = job, total, done, {}
        self.lock = threading.Lock()
        self._show()

    def update(self, item, text, **facts):
        """facts: size_mb, seconds_left - what a card shows next to the percentage."""
        with self.lock:
            self.active[item] = text
            percent = re.search(r'(\d+)%', text)
            if self.job is not None:
                self.job.items[item] = dict({'state': 'running', 'note': text,
                                             'percent': int(percent.group(1)) if percent else None}, **facts)
            self._show()

    def finished(self, item):
        with self.lock:
            self.done += 1
            self.active.pop(item, None)
            if self.job is not None:
                self.job.items[item] = {'state': 'finished', 'percent': 100}
            self._show()

    def _show(self):
        if self.job is not None:
            self.job.progress = '; '.join(['%d of %d done' % (self.done, self.total)] + list(self.active.values())[:8])


# what a stopped or failed yt-dlp download leaves behind: partial files, and the separate video/audio
# streams (N.title [id].f616.mp4) when joining them failed
LEFTOVER = r'\.(part|ytdl|temp)$|\.part-Frag\d+|\.f\d+(-\d+)?\.(mp4|webm|m4a|mkv|mov)$'


def _remove_partial_video(folder, number):
    """Remove what a stopped or failed yt-dlp download left behind (N.title [id].mp4.part, .ytdl, ...)."""
    try:
        for name in os.listdir(folder):
            if name.startswith('%d.' % number) and re.search(LEFTOVER, name):
                os.remove(os.path.join(folder, name))
    except OSError:
        pass
