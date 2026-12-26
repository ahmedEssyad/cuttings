"""The size and orientation of every file recorded in the manifest (pictures, captures, videos, clips)."""
import os
import shutil
import tempfile

from mcp.server.mcpserver.exceptions import ToolError

from cuttings.mcp_server import imaging
from cuttings.media import bars, shapes

PICTURES = ('.jpg', '.jpeg', '.png', '.webp', '.gif', '.bmp', '.tif', '.tiff', '.avif')
VIDEOS = ('.mp4', '.mov', '.mkv', '.webm', '.m4v')


def measure(path):
    """(width, height) as shown (a phone picture or video may be stored turned), or None."""
    extension = os.path.splitext(path or '')[1].lower()
    try:
        if extension in PICTURES:
            with imaging.open_image(path) as picture:
                width, height = picture.size
                turned = (picture.getexif() or {}).get(0x0112) in (5, 6, 7, 8)
            return (height, width) if turned else (width, height)
        if extension in VIDEOS:
            from cuttings.mcp_server import project_videos   # it loads the tools: not at import
            return project_videos.video_streams(path)[:2]
    except (ToolError, OSError, ValueError, SyntaxError):
        pass
    return None


def stamp(entry):
    """entry with 'width', 'height' and 'orientation' of its file as saved (a search result's size is what
    the site said, not always what was fetched), when it has a file that can be read; a downloaded picture
    also gets 'inner_picture' when bars were added around the real picture."""
    if entry.get('file') and not entry.get('orientation'):
        size = measure(entry['file'])
        if size:
            entry['width'], entry['height'] = int(size[0]), int(size[1])
            entry['orientation'] = shapes.orientation(*size)
            if entry.get('type') in ('image', 'video') and 'inner_picture' not in entry:
                inner = (inner_picture if entry['type'] == 'image' else video_inner_picture)(entry['file'])
                if inner:
                    entry['inner_picture'] = inner
    return entry


def video_inner_picture(path, frames=4):
    """bars.inner_picture of a video, from a few frames spread over it: a re-upload with a frame or blurred
    bars added (a 16:9 picture posted as a 9:16 video). None without bars, or when it cannot be read."""
    work = tempfile.mkdtemp(prefix='cuttings-bars-')
    try:
        import numpy
        from cuttings.mcp_server import project_videos, sandbox   # they load the tools: not at import
        duration, _ = sandbox.probe_video(path)
        grey = []
        for frame in project_videos.sample_frames(path, 0, duration, work, width=360, count=frames):
            with imaging.open_image(frame) as picture:
                grey.append(numpy.asarray(picture.convert('L')))
        return bars.inner_picture(grey)
    except Exception:
        return None
    finally:
        shutil.rmtree(work, ignore_errors=True)


def inner_picture(path):
    """bars.inner_picture of a picture file (None when it has no added bars, or cannot be read)."""
    try:
        import numpy
        with imaging.open_image(path) as picture:
            picture.draft('L', (720, 720))
            grey = picture.convert('L')
            grey.thumbnail((480, 480))
        return bars.inner_picture([numpy.asarray(grey)])
    except Exception:
        return None


def shape_notes(entry, wanted):
    """Lines for a reply: the shapes (of the project's profile) this picture is too small to fill sharply."""
    if not (wanted and entry.get('width') and entry.get('height')):
        return []
    small = shapes.small_for(entry['width'], entry['height'], wanted)
    if not small:
        return []
    larger = (entry.get('picture_search') or {}).get('larger')
    hint = ('a larger copy was found: download([%r])' % larger['id'] if larger and larger.get('id') else
            'search_by_picture(%r) looks for a larger copy' % entry.get('id')) if entry.get('source_url') else ''
    return ['    small for %s%s' % ('; '.join(small), ' - ' + hint if hint else '')]
