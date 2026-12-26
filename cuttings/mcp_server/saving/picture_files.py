"""Saving pictures: parallel fetches, a few per site, duplicates found by fingerprint."""

import os
import threading
from contextlib import contextmanager
from urllib.parse import urlparse

from cuttings.mcp_server import config, dimensions, failures, imaging, privacy, profiles, state


def video_workers():
    """Videos downloaded at the same time: CUTTINGS_PARALLEL_VIDEOS (1-8, default 4)."""
    try:
        return min(8, max(1, int(os.environ.get('CUTTINGS_PARALLEL_VIDEOS', '4'))))
    except ValueError:
        return 4


_site_slots, _site_slots_lock = {}, threading.Lock()


@contextmanager
def site_slot(url):
    """At most PER_SITE downloads from one site at a time."""
    host = (urlparse(url or '').hostname or '').lower()
    with _site_slots_lock:
        slot = _site_slots.setdefault(host, threading.BoundedSemaphore(config.PER_SITE))
    with slot:
        yield


def save_pictures(pictures, project, job, progress, max_px):
    """{position: lines}. The slow part of each picture (fetching it unless the search already did,
    fingerprinting it, the video-ready copy) runs in parallel; checking for duplicates, numbering and the
    manifest run in the order of the ids."""
    folder = state.session.project_dir('images', project)
    cache = state.session.project_dir('.cache', project)
    entries = state.session.manifest(project)  # read once: also holds the pictures saved by this call
    cancelled = lambda: job is not None and job.cancel.is_set()  # noqa: E731

    def prepare(item, record):
        if cancelled():
            return None
        temp = record.get('cached_file')
        if not temp or not os.path.isfile(temp):
            with site_slot(record['url']):
                status, message, temp = state.session.images.fetch_to_file(record['url'], cache, socket_timeout=15)
            if status != 'success':
                return {'error': message}
        digest, picture_hash = imaging.fingerprint(temp)
        ready, note = None, ''
        if max_px:
            try:
                ready, note = imaging.video_ready(temp, max_px)
            except Exception as e:
                note = 'no video-ready copy: %s' % failures.plain_error(e)
        return {'temp': temp, 'digest': digest, 'hash': picture_hash, 'ready': ready, 'note': note}

    def forget_files(record, got):
        if got.get('ready') and got['ready'] != got['temp']:
            state.session.images.remove_file(got['ready'])
        if got['temp'] != record.get('cached_file'):
            state.session.images.remove_file(got['temp'])

    results = {}
    with state.ProjectPool(max_workers=min(config.IMAGE_WORKERS, len(pictures)), thread_name_prefix='cuttings-image') as pool:
        prepared = [(position, item, record, flagged, pool.submit(prepare, item, record))
                    for position, item, record, flagged in pictures]
        for position, item, record, flagged, future in prepared:
            try:
                got = future.result()
            except Exception as e:
                got = {'error': failures.plain_error(e)}
            try:
                if got is not None and 'temp' in got and cancelled():
                    forget_files(record, got)
                    got = None
                results[position] = _store_picture(item, record, flagged, got, entries, folder, project, max_px,
                                                   forget_files)
            except Exception as e:
                results[position] = ['%s: %s' % (item, failures.plain_error(e))]
            progress.finished(item)
    return results


def _store_picture(item, record, flagged, got, entries, folder, project, max_px, forget_files):
    if got is None:
        return ['%s: not started (cancelled)' % item]
    if 'error' in got:
        return ['%s: %s' % (item, got['error'])]
    temp, digest, picture_hash = got['temp'], got['digest'], got['hash']
    same = imaging.same_picture(entries, digest, picture_hash)
    if same and record.get('larger_version_of') and same.get('sha256') != digest:
        same = None      # a verified larger copy of a picture of the project: saved next to it, never over it
    if same:
        forget_files(record, got)
        record['file'] = same['file']
        lines = ['%s: not saved again - the same picture is already in the project as %s%s'
                 % (item, same['file'], '' if same.get('sha256') == digest else ' (resized or recompressed)')]
        if max_px and same.get('file') and os.path.isfile(same['file']):
            lines.append(_ready_copy_of(same, max_px, project))
        return lines
    name = imaging.image_file_name(state.session.images, record)
    with state.session.files_lock:
        number = state.session.next_number(folder)
        status, message, file_name, path = state.session.images.store_image(
            temp, state.session.project_dir(project=project), 'images', name, number, None, False, None, '')
    if status != 'success':
        state.session.release_number(folder, number)
        if got.get('ready') and got['ready'] != temp:
            state.session.images.remove_file(got['ready'])
        return ['%s: %s' % (item, message)]
    record['cached_file'] = None
    record['file'] = path
    ready = None
    if got.get('ready') == temp:
        ready = path  # small enough: the original is the video-ready file
    elif got.get('ready'):
        # '<cache>/tmpab12 (2400px).jpg' -> '<images>/7.boat (2400px).jpg'
        ready = os.path.splitext(path)[0] + got['ready'][len(os.path.splitext(temp)[0]):]
        os.replace(got['ready'], ready)
    entry = {'type': 'image', 'id': item, 'file': path, 'source_url': record['url'], 'video_ready': ready,
             'sha256': digest, 'dhash': picture_hash, 'page': record.get('page'), 'site': record.get('site'),
             'title': record.get('title'), 'query': record.get('query'), 'width': record.get('width'),
             'height': record.get('height'), 'license_hint': record.get('license_hint'),
             'do_not_show': flagged or None, 'author': record.get('author'), 'license': record.get('license'),
             'license_url': record.get('license_url'), 'official': record.get('official'),
             'people': record.get('people') or None}
    if record.get('larger_version_of'):
        entry['larger_version_of'] = record['larger_version_of']
    for key in ('published', 'found_on', 'post'):         # a post's or album's photo: its date and where it was
        if record.get(key):
            entry[key] = record[key]
    state.session.add_to_manifest(entry, project)
    entries.append(entry)
    lines = ['%s: saved %s (%sx%s, %s)%s' % (item, path, entry.get('width') or '?', entry.get('height') or '?',
                                             entry.get('orientation') or 'size not read', privacy.flag_note(flagged))]
    lines += dimensions.shape_notes(entry, profiles.shapes_wanted(project=project))
    if entry.get('inner_picture'):
        lines.append('    bars were added around the picture (%s): the real picture is the box %s (inner_picture)'
                     % (entry['inner_picture']['bars'], entry['inner_picture']['box']))
    if max_px:
        lines.append('    video-ready: %s (%s)' % (ready, got['note']) if ready and ready != path
                     else '    video-ready: the original (%s)' % got['note'])
    return lines


def _ready_copy_of(entry, max_px, project=None):
    """The video-ready copy (max_px) of a picture already in the project, made from its saved file and
    recorded in its manifest entry (tags and checks stay)."""
    try:
        ready, note = imaging.video_ready(entry['file'], max_px)
    except Exception as e:
        return '    video-ready: not made (%s)' % failures.plain_error(e)

    def change(entries):
        for e in entries:
            if e.get('file') == entry['file']:
                e['video_ready'] = ready
        return entries
    state.session.change_manifest(change, project)
    entry['video_ready'] = ready
    return ('    video-ready: %s (%s), made from the saved file' % (ready, note) if ready != entry['file']
            else '    video-ready: the original (%s)' % note)
