"""Pictures with no public address (a frame of a video, a screenshot, a local file): searching them means
sending Google a copy, so it happens only when the user agreed, one picture a call. What is sent is a JPEG
copy, scaled down, without the file's metadata (place, camera, dates); it is deleted afterwards."""
import hashlib
import os
import subprocess
import tempfile
from contextlib import contextmanager

from mcp.server.mcpserver.exceptions import ToolError

from cuttings.mcp_server import asset_checks, imaging, safety, sandbox, state

MAX_SIDE = 1600           # the copy sent is no larger than this (Lens works on about 1000 px)
FRAMES_FOLDER = '.picture_search'
ASK = ('Searching it means sending Google a copy of the picture. Ask the user about THIS picture; '
       'upload=True (for this call only) once they agreed')


def is_picture(path):
    try:
        with imaging.open_image(path) as opened:
            opened.verify()
        return True
    except Exception:
        return False


def find(item):
    """The manifest entry of item (any kind with a file), or an entry made for a file in the project."""
    entries = [e for e in state.session.manifest() if e.get('file') and os.path.isfile(e['file'])]
    entry = asset_checks.find_entry(entries, item)
    if entry is not None:
        return entry
    try:
        path = safety.project_file(item)
    except ToolError:
        return None
    return {'id': os.path.basename(path), 'file': path, 'unlisted': True}


def subject(entry, at=None):
    """What is searched for entry: itself when its file is a picture, or the frame at `at` seconds of its
    video (an entry of its own: {'id': 'vid-1@12.5s', 'file', 'sha256', 'frame_of', 'at'})."""
    if is_picture(entry['file']):
        return entry
    if at is None:
        raise ToolError('%s is a video: give at=<seconds> for the frame to search (video_frames shows them).'
                        % entry['id'])
    if at < 0:
        raise ToolError('at is the time of the frame in seconds, from the start of the video.')
    folder = state.session.project_dir(FRAMES_FOLDER)
    out = os.path.join(folder, 'frame-%s.jpg' % hashlib.sha256(
        ('%s@%.2f' % (entry['file'], at)).encode()).hexdigest()[:16])
    try:
        done = sandbox.run_media('ffmpeg', ['-y', '-ss', '%.3f' % at, '-i', 'file:' + safety.project_file(entry['file']),
                                            '-frames:v', '1', '-q:v', '2', 'file:' + out])
    except (OSError, subprocess.SubprocessError) as e:
        raise ToolError('The frame could not be read (%s).' % (str(e)[:120] or type(e).__name__))
    if done.returncode != 0 or not os.path.isfile(out) or not os.path.getsize(out):
        raise ToolError('%s has no frame at %.1f s.' % (entry['id'], at))
    with open(out, 'rb') as f:
        digest = hashlib.sha256(f.read()).hexdigest()
    return {'id': '%s@%ss' % (entry['id'], ('%.2f' % at).rstrip('0').rstrip('.')), 'file': out, 'sha256': digest,
            'frame_of': entry['id'], 'at': at, 'do_not_show': entry.get('do_not_show'), 'site': entry.get('site'),
            'title': entry.get('title')}


@contextmanager
def prepared(path):
    """The path of the copy that is sent: JPEG, at most MAX_SIDE a side, no metadata. Deleted on leaving."""
    with imaging.open_image(path) as opened:
        picture = opened.convert('RGB')
    picture.thumbnail((MAX_SIDE, MAX_SIDE))
    handle, copy = tempfile.mkstemp(suffix='.jpg', prefix='cuttings-search-')
    os.close(handle)
    try:
        picture.save(copy, 'JPEG', quality=88)        # a new file: nothing of the original's metadata
        yield copy
    finally:
        try:
            os.remove(copy)
        except OSError:
            pass
