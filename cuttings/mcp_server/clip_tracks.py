"""What an editor needs to frame a clip in any shape without the clip being cropped for one: where the faces
and the subject are every half second, where the shots change, and the real picture when bars were added
around it. Measured on the clip file; faces are located and followed, never identified."""
import os
import re
import shutil
import subprocess
import tempfile

from cuttings.mcp_server import config, failures, imaging, sandbox
from cuttings.media import bars, detection, models, saliency, tracks
from cuttings.research import story_moments

SCENE_CHANGE = 0.35       # ffmpeg's scene score above which two frames are different shots (as harvest_moments)
BAR_FRAMES = 8


def shot_changes(path, length):
    """Times (seconds from the start) at which the shot changes inside the clip."""
    try:
        found = sandbox.run_media('ffmpeg', ['-v', 'info', '-nostats', '-i', 'file:' + path, '-an', '-vf',
                                             "scale=320:-2,select='gt(scene,%s)',showinfo" % SCENE_CHANGE,
                                             '-f', 'null', '-'], timeout=60 + length * 2,
                                  cpu_seconds=config.MEDIA_CPU_SECONDS + length * 4)
    except (OSError, subprocess.SubprocessError):
        return []
    return [round(t, 2) for t in story_moments.parse_scenes(found.stderr or '') if 0.2 <= t <= length - 0.2]


def measure(path, length, spoken=()):
    """{'track': tracks.build(...), 'cuts': [seconds], 'inner_picture': bars.inner_picture(...) or None,
    'note': what could not be measured} of the clip at path, length seconds long. spoken: the times (from
    the clip's start) at which a word is said."""
    import numpy
    step, times = tracks.steps(length)
    cuts = shot_changes(path, length)
    work = tempfile.mkdtemp(prefix='cuttings-track-')
    note = ''
    try:
        made = sandbox.run_media('ffmpeg', ['-y', '-i', 'file:' + path, '-vf', 'fps=1/%.4f,scale=640:-2' % step,
                                            '-q:v', '3', 'file:' + os.path.join(work, 't%04d.jpg')],
                                 timeout=60 + length * 2, cpu_seconds=config.MEDIA_CPU_SECONDS + length * 4)
        names = sorted(n for n in os.listdir(work) if re.match(r't\d+\.jpg$', n)) if made.returncode == 0 else []
        paths = [os.path.join(work, n) for n in names][:len(times)]
        if not paths:
            return {'track': None, 'cuts': cuts, 'inner_picture': None, 'note': 'no frame could be read'}
        try:
            faces = detection.detect_faces(paths, models.face_model(), min_score=0.85)
        except Exception as e:
            faces, note = [[] for _ in paths], 'faces not looked for (%s)' % failures.plain_error(e)
        subjects, grey = {}, []
        for moment, frame in zip(times, paths):
            with imaging.open_image(frame) as picture:
                small = numpy.asarray(picture.convert('L').resize((320, max(2, int(320 * picture.size[1] / picture.size[0])))))
            box = saliency.subject_box(small)
            if box:
                subjects[moment] = [round(v, 4) for v in box]
            grey.append(small)
        track = tracks.build(list(zip(times, faces)), cuts, subjects, spoken, step)
        spread = grey[::max(1, len(grey) // BAR_FRAMES)][:BAR_FRAMES]
        return {'track': track, 'cuts': cuts, 'inner_picture': bars.inner_picture(spread), 'note': note}
    finally:
        shutil.rmtree(work, ignore_errors=True)


def in_clip(box, crop):
    """A box of the source frame (fractions) as a box of the clip's frame, cut to it; None when outside.
    crop: the clip's part of the source (x, y, w, h as fractions)."""
    x, y, w, h = box
    cx, cy, cw, ch = crop
    left, top = max(x, cx), max(y, cy)
    right, bottom = min(x + w, cx + cw), min(y + h, cy + ch)
    if right <= left or bottom <= top:
        return None
    return [round(v, 4) for v in ((left - cx) / cw, (top - cy) / ch, (right - left) / cw, (bottom - top) / ch)]


def lines(found, aspect_changed=False):
    """What the reply says of a measure()."""
    out = []
    if found.get('track'):
        out.append('Track for framing (in the manifest: faces and subject as boxes, shares of the frame from the '
                   'top left): ' + tracks.summary(found['track']))
    cuts = found.get('cuts') or []
    out.append('Shot changes inside the clip at %s s (cuts, in the manifest)' % ', '.join('%.1f' % c for c in cuts[:12])
               if cuts else 'One shot: no shot change inside the clip')
    inner = found.get('inner_picture')
    if inner:
        out.append('The picture sits inside %s bars (%s): the real picture is the box %s (inner_picture) - an editor '
                   'can crop back to it' % (inner['bars'], inner['sides'], inner['box']))
    if aspect_changed:
        out.append("This clip is cropped to one shape for good. For a cut rendered in several shapes, "
                   "aspect='original' keeps the whole frame, and the track lets the editor frame each shape")
    if found.get('note'):
        out.append('Note: ' + found['note'])
    return out
