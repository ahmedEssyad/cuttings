"""Saving videos: one key per video, larger versions, numbering when each finishes."""

import os
import re
import shutil
import tempfile
from urllib.parse import urlparse

from mcp.server.mcpserver.exceptions import ToolError

from cuttings.mcp_server import (
    failures, formatting, jobs, links, metadata, project_videos, safety, state)
from cuttings.mcp_server.saving import part_fallback, tracking, video_limits
from cuttings.search import google_links
from cuttings.search.videos.client import VideoSearch


TRACKING_PARAMS = {'fbclid', 'gclid', 'si', 'feature', 'ref', 'ref_src', 'igshid', 'igsh', 'mibextid', 'rdid', 's'}


def video_key(url):
    """What identifies a video across forms of its address: a YouTube id, else the address without
    tracking parameters, fragment and trailing slash. The rest of the query stays: on many sites it names
    the video (facebook.com/watch?v=123 and ?v=456 are two videos)."""
    found = re.search(r'(?:youtube\.com/(?:watch\?(?:.*&)?v=|shorts/|embed/)|youtu\.be/)([\w-]{11})', url or '')
    if found:
        return 'youtube:' + found.group(1)
    from urllib.parse import parse_qsl, urlencode
    parts = urlparse((url or '').split('#')[0])
    query = sorted((k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True)
                   if not k.lower().startswith('utm_') and k.lower() not in TRACKING_PARAMS)
    key = ((parts.netloc or '').lower().removeprefix('www.').removeprefix('m.') + parts.path).rstrip('/')
    return key + ('?' + urlencode(query) if query else '')


def claim_key(url, part=None):
    """What one download may hold once: a video, or one part of it."""
    return video_key(url) + ('#%s-%s' % part if part else '')


def _same_video(a, b):
    return bool(a and b) and not google_links.is_google_link(a) and video_key(a) == video_key(b)


def _shorter_side(path):
    try:
        width, height, _, _ = project_videos.video_streams(path)
        return min(width, height)
    except ToolError:
        return None


def best_offered(entry):
    """The largest size worth asking the site for: what it lists (best_resolution), but never more than a
    download of it actually gave (largest_fetched): a size the site lists but does not deliver is not advised."""
    best, fetched = entry.get('best_resolution'), entry.get('largest_fetched')
    return min(best, fetched) if best and fetched else (fetched or best)


def _set_entry(file, values, project=None):
    def change(entries):
        for e in entries:
            if e.get('file') == file:
                e.update(values)
        return entries
    state.session.change_manifest(change, project)


def _video_in_project(project, *urls, part=None):
    """The project's copy of a video (its larger version when one was downloaded later), or None. A part of
    a video is not the video; with part: the whole video, else a saved part that holds the part asked for."""
    found = [e for e in state.session.manifest(project) if e.get('type') == 'video' and e.get('file')
             and os.path.isfile(e['file']) and any(_same_video(e.get('source_url'), u) or
                                                   _same_video(e.get('page'), u) for u in urls)]
    whole = [e for e in found if not e.get('part')]
    found = whole or [e for e in found if part and video_limits.covers(e, part)]
    current = [e for e in found if not (e.get('replaced_by') and os.path.isfile(e['replaced_by']))]
    return current[-1] if current else (found[-1] if found else None)


def _real_address(record, job, progress, item):
    """The video's own address when the search gave a Google link. One lookup at a time (Google makes each
    one wait longer); when the background lookup job finds this one first, its answer is used."""
    link = record.get('google_link') or record['url']
    progress.update(item, '%s: looking up its address (Google makes each one wait longer)' % item)
    while not state.session.resolve_lock.acquire(timeout=1):
        if not google_links.is_google_link(record['url']):
            return record['url']
        if job is not None and job.cancel.is_set():
            raise jobs.Cancelled('cancelled')
    try:
        if not google_links.is_google_link(record['url']):
            return record['url']
        url, why = links.google_link(link, job.cancel if job is not None else None, tool='download')
    finally:
        state.session.resolve_lock.release()
    if why:
        raise ToolError('its address could not be looked up now (%s); download it again later' % why)
    record['url'] = url
    return url


def _have_it(item, already, part):
    """The line for a part asked of a video the project already holds (whole, or a part that holds it)."""
    have = already.get('part')
    if not have:
        return ['%s: not downloaded - the whole video is already in the project as %s. To cut that part from it: '
                'cut_clip(%r, start=%s, end=%s)' % (item, already['file'], item, part[0], part[1])]
    return ['%s: not saved again - that part is already in the project as %s (it holds %s of the video; 0:00 in '
            'this file is %s in the video)' % (
                item, already['file'], video_limits.part_text((have['start'], have.get('end'))).replace('-', ' to '),
                formatting.clock(have['start']))]


def save_video(item, record, flagged, project, max_height, max_size_mb, job, progress, claims, part=None):
    """Download one video (next to other videos) into a folder of its own; part (start, end): only that
    part of it. Returns its lines, or once downloaded a _FinishVideo that numbers it and records it, called
    in the order of ids."""
    finish = None
    try:
        if job is not None and job.cancel.is_set():
            return ['%s: not started (cancelled)' % item]
        url = record['url']
        record.pop('not_saved', None)
        already = _video_in_project(project, url, part=part)
        if not already and google_links.is_google_link(url):
            url = _real_address(record, job, progress, item)
            already = _video_in_project(project, url, part=part)
        larger_of = None
        if already and part:
            record['file'] = already['file']
            return _have_it(item, already, part)
        if already:
            record['file'] = already['file']
            have = _shorter_side(already['file'])
            best = best_offered(already)
            if not (have and max_height > have * 1.05 and (best is None or best > have * 1.05)):
                why = ''
                if have and max_height > have * 1.05:
                    why = ' at %dp, the largest the site gives (asked for %dp)' % (have, max_height)
                return ['%s: not saved again - this video is already in the project as %s%s' % (item, already['file'], why)]
            larger_of = (already, have)   # a larger version was asked for and may exist: fetch it
        problem = safety.url_problem(url)
        if problem:
            return ['%s: refused %s: %s' % (item, url, problem)]
        with claims['lock']:
            other = claims['keys'].setdefault(claim_key(url, part), item)
        if other != item and not larger_of:
            return ['%s: not saved again - the same video as %s in this download' % (item, other)]
        folder = state.session.project_dir('videos', project)
        # most of the time for short videos goes into getting the video's info (YouTube's checks)
        progress.update(item, '%s: getting video info' % item)
        # Google cuts long titles with "..."; the file name should not end like that
        title = re.sub(r'(\s*(\.\.\.|\u2026))+$', '', record.get('title') or '').strip() or None
        incoming = tempfile.mkdtemp(prefix='.incoming-', dir=folder)
        finish = _FinishVideo(item, record, flagged, project, url, folder, incoming)
        finish.larger_of, finish.part = larger_of, part
        videos = VideoSearch()  # one per download: it keeps the last video's info
        expected = {}       # what the whole download weighs, known once the site's formats are chosen
        limit = max(1, int(max_size_mb))

        def show(text, **facts):
            progress.update(item, text, **facts)
        height, fitted = max_height, None
        while True:     # at most twice: over the limit at the size asked for, the best size that fits is taken
            status, message, path, finish.whole_taken = part_fallback.fetch(
                videos, url, incoming, height, title, limit, job, item, show, expected, record, part)
            facts = record.get('not_saved') or {}
            if status != 'refused' or fitted or larger_of or not facts.get('fit'):
                break
            fitted = {'height': facts['fit']['height'], 'asked_height': facts['height'], 'asked_mb': facts['size_mb'],
                      'limit_mb': limit}
            height = fitted['height']
            record.pop('not_saved')
            show('%s: too big at %sp for the %d MB limit, taking %dp' % (item, facts['height'], limit, height))
        if status != 'success':
            if job is not None and job.cancel.is_set():
                return ['%s: cancelled' % item]
            if status == 'too_large':       # found while fetching: the site had not said the size
                record['not_saved'] = {'reason': 'too_large', 'limit_mb': limit, 'size_mb': None, 'sizes': []}
                message += ('; nothing was kept. Raise the limit (max_size_mb), or take only a part of it (start and end).')
            elif status != 'refused':
                record['not_saved'] = {'reason': 'failed'}
            return ['%s: %s' % (item, message.strip().split('\n')[0])]
        finish.seconds, finish.fitted = expected.get('seconds'), fitted
        if finish.whole_taken and expected.get('cut_start') is not None:    # where the cut file really starts
            finish.part = (expected['cut_start'], part[1])
        finish.path, finish.info = path, getattr(videos, 'last_info', None)
        done, finish = finish, None
        return done
    except jobs.Cancelled:
        return ['%s: cancelled' % item]
    except Exception as e:  # one video must not stop the others
        return ['%s: %s' % (item, failures.plain_error(e))]
    finally:
        if finish is not None:  # not downloaded
            finish.discard()
        progress.finished(item)


class _FinishVideo(object):
    """A downloaded video waiting for its number: called (in the order of ids) it moves the file into the
    videos folder as N.<title> [id].mp4 and records it in the manifest."""

    def __init__(self, item, record, flagged, project, url, folder, incoming):
        self.item, self.record, self.flagged, self.project, self.url = item, record, flagged, project, url
        self.folder, self.incoming, self.path, self.info = folder, incoming, None, None
        self.larger_of = None   # (manifest entry, its shorter side) when this is a larger version of it
        self.part, self.seconds = None, None    # (start, end) when only a part was fetched; the video's length
        self.fitted = None      # a smaller size was taken: the size asked for is over the limit
        self.whole_taken = ''   # why the whole video was fetched and the part cut from it, when it was

    def discard(self):
        shutil.rmtree(self.incoming, ignore_errors=True)

    def __call__(self):
        if self.larger_of:
            old, have = self.larger_of
            got = _shorter_side(self.path)
            if not got or got <= have * 1.05:
                # the site gave no larger file: say so once, and stop advising it (largest_fetched)
                self.discard()
                _set_entry(old['file'], {'largest_fetched': got or have}, self.project)
                return ['%s: not saved again - the site gave %dp again, no larger version (asked for more); '
                        'cut_clip will not suggest a bigger download for it any more' % (self.item, got or have)]
        try:
            with state.session.files_lock:
                number = state.session.next_number(self.folder)
                final = os.path.join(self.folder, re.sub(r'^\d+\.', '%d.' % number, os.path.basename(self.path)))
                os.replace(self.path, final)
        except OSError as e:
            return ['%s: %s' % (self.item, failures.plain_error(e))]
        finally:
            self.discard()
        record = self.record
        record['file'] = final
        # credits details from the video site itself (full title, uploader, upload date, licence),
        # falling back to what the search showed
        meta = metadata.video_meta(self.info)
        # yt-dlp reports a licence only when it is not the platform's default (e.g. Creative Commons)
        licence = meta['license'] or (
            'standard YouTube licence: the creator keeps the rights - ask permission before reuse'
            if (meta['platform'] or '').lower() == 'youtube' else 'unknown - videos belong to their creators')
        entry = {'type': 'video', 'id': self.item, 'file': final, 'source_url': self.url, 'site': record.get('site'),
                 'channel': meta['channel'] or record.get('channel'), 'title': meta['title'] or record.get('title'),
                 'duration': record.get('duration'), 'query': record.get('query'), 'license_hint': licence,
                 'do_not_show': self.flagged or None, 'official': record.get('official'),
                 'found_on': record.get('found_on')}
        entry.update((key, value) for key, value in meta.items()
                     if value and key not in ('title', 'channel', 'license'))
        if self.fitted:
            entry['fitted_to_limit'] = self.fitted
        if self.whole_taken:
            entry['part_cut_from_whole'] = True
        if self.part:       # times in this file start at 0: 'start' is where that is in the video
            last = self.part[1] if self.part[1] is not None else self.seconds
            entry['part'] = {'start': self.part[0], 'end': self.part[1], 'video_duration': entry.get('duration'),
                             'video_seconds': self.seconds}
            entry['duration'] = formatting.clock(last - self.part[0]) if last is not None else None
            entry['duration_seconds'] = last - self.part[0] if last is not None else None
        if self.larger_of:
            entry['larger_version_of'] = self.larger_of[0]['file']
            _set_entry(self.larger_of[0]['file'], {'replaced_by': final, 'largest_fetched': _shorter_side(final)},
                       self.project)
        state.session.add_to_manifest(entry, self.project)
        if self.larger_of:
            return ['%s: saved %s - a larger version (%dp) of %s; clips cut from now on should use it' % (
                self.item, final, _shorter_side(final) or 0, os.path.basename(self.larger_of[0]['file']))]
        said = []
        if self.part:
            last = self.part[1] if self.part[1] is not None else self.seconds
            said.append('%s of the video, from %s, at full quality (%s). 0:00 in this file is %s in the video' % (
                video_limits.length(last - self.part[0]) if last is not None else 'the end',
                video_limits.part_text(self.part, self.seconds).replace('-', ' to '),
                tracking.megabytes(os.path.getsize(final)), formatting.clock(self.part[0])))
        if self.fitted:
            said.append(video_limits.fitted_text(self.fitted))
        how = '. %s%s' % (self.whole_taken[:1].upper(), self.whole_taken[1:]) if self.whole_taken else ''
        return ['%s: saved %s%s%s' % (self.item, final, ' - ' + '. Saved '.join(said) if said else '', how)]
