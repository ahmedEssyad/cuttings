"""What a clip shows: faces, text, broadcast overlays, source quality; blurred faces."""

import os
import re
import shutil
import subprocess
import tempfile
import time as _time
from concurrent.futures import ThreadPoolExecutor
try:
    import resource  # POSIX: CPU and memory limits for ffmpeg
except ImportError:  # Windows
    resource = None

from PIL import Image as PILImage

from mcp.server.mcpserver.exceptions import ToolError

from cuttings.mcp_server import config, failures, imaging, project_videos, sandbox
from cuttings.media import broadcast, detection, face_blur, footage_quality, framing, models
from cuttings.research import ocr


def analyse(path, start, end, faces=True, text=False):
    """(faces, text) found in FACE_SAMPLES frames between start and end: where faces are (not who they
    are) and where burned-in text is (not what it says); None for what was not asked."""
    try:
        import cv2  # noqa: F401
    except ImportError:
        raise ToolError('Reframing needs OpenCV: pip install opencv-python-headless (included in cuttings).')
    try:
        face_path = models.face_model() if faces else None
        text_path = models.text_model() if text else None
    except Exception as e:
        raise ToolError('Could not get a detection model: %s.' % failures.plain_error(e))
    work = tempfile.mkdtemp(prefix='cuttings-frames-')
    try:
        frames = project_videos.sample_frames(path, start, end, work)
        return (detection.detect_faces(frames, face_path) if faces else None,
                detection.detect_text(frames, text_path) if text else None)
    finally:
        shutil.rmtree(work, ignore_errors=True)


SCAN_POOL = ThreadPoolExecutor(max_workers=2, thread_name_prefix='cuttings-scan')
OVERLAY_SAMPLES = 20      # frames read for broadcast overlays in a clip's part of the source (at most one a second)
UPSCALED_SHARE = 0.375    # real detail at or under this share of the size: the video was blown up


def _overlay_samples(path, start, end, work, step):
    """[(time, frame path)] every step seconds between start and end, 1280 px wide, in one ffmpeg pass."""
    result = sandbox.run_media('ffmpeg', ['-y', '-ss', '%.3f' % start, '-i', 'file:' + path, '-t', '%.3f' % (end - start),
                                  '-vf', 'fps=1/%.3f,scale=1280:-2' % step, '-q:v', '3',
                                  'file:' + os.path.join(work, 'o%03d.jpg')], timeout=60 + (end - start) * 2,
                       cpu_seconds=config.MEDIA_CPU_SECONDS + (end - start) * 4)
    frames = sorted(n for n in os.listdir(work) if re.match(r'o\d+\.jpg$', n)) if result.returncode == 0 else []
    return [(start + step * (i + 0.5), os.path.join(work, n)) for i, n in enumerate(frames)]


def source_quality(path, start, end, frames=None, faces=None, overlays=None):
    """The source's quality in start..end: its size, its real detail (a video blown up from a smaller one
    looks soft), whether it looks like a webcam or a video call, and its burned-in overlays.
    frames: [(time, frame path)] already taken (1280 px wide), faces found in them, overlays found."""
    import numpy
    width, height, _, _ = project_videos.video_streams(path)
    quality = {'width': width, 'height': height}
    work = tempfile.mkdtemp(prefix='cuttings-quality-')
    try:
        native = []
        for k in range(3):
            moment = start + (end - start) * (k + 0.5) / 3
            out = os.path.join(work, 'n%d.pgm' % k)   # greyscale, uncompressed: quick to write and read
            result = sandbox.run_media('ffmpeg', ['-y', '-ss', '%.3f' % moment, '-i', 'file:' + path, '-frames:v', '1',
                                          '-pix_fmt', 'gray', 'file:' + out])
            if result.returncode == 0 and os.path.isfile(out):
                with PILImage.open(out) as picture:
                    native.append(numpy.asarray(picture.convert('L')))
        share = footage_quality.detail_size(native) if native else None
        if share is not None:
            quality['detail_share'] = share
            if share <= UPSCALED_SHARE:
                quality['real_detail'] = int(round(min(width, height) * share))
                quality['upscaled'] = True
        small = []
        for _, frame in (frames or [])[:16]:
            with imaging.open_image(frame) as picture:
                small.append(numpy.asarray(picture.convert('L').resize((320, max(2, int(320 * picture.size[1] / picture.size[0]))))))
        if faces is not None:
            label, reasons = footage_quality.call_like(faces, small if len(small) >= 3 else None,
                                                   share, min(width, height))
            if label:
                quality['call'], quality['call_reasons'] = label, reasons
    except Exception:
        pass
    finally:
        shutil.rmtree(work, ignore_errors=True)
    if overlays is not None:
        quality['overlays'] = sorted(set('%s "%s"' % (o['kind'], o['text']) for o in overlays))[:8]
    return quality


def scan_part(path, start, end):
    """Broadcast overlays and quality of start..end of a video: ({'overlays', 'quality', 'step', 'note'}).
    Text is read with macOS Vision; elsewhere only picture logos (still corners) are found."""
    length = max(0.1, end - start)
    step = max(1.0, length / OVERLAY_SAMPLES)
    work = tempfile.mkdtemp(prefix='cuttings-overlays-')
    note = ''
    try:
        samples = _overlay_samples(path, start, end, work, step)
        paths = [f for _, f in samples]
        read = {}
        if paths:
            try:
                read = ocr.read_text(paths)
            except (ocr.OcrUnavailable, OSError, subprocess.SubprocessError) as e:
                note = 'overlay words not read (%s): only picture logos were looked for' % failures.plain_error(e)
        overlays = broadcast.broadcast_overlays([(t, read.get(f) or []) for t, f in samples], step)
        try:
            import numpy
            grey = []
            for _, frame in samples:
                with imaging.open_image(frame) as picture:
                    grey.append(numpy.asarray(picture.convert('L').resize(
                        (320, max(2, int(320 * picture.size[1] / picture.size[0]))))))
            for box in broadcast.static_marks(grey):
                if not any(o['kind'] == 'logo' and broadcast.overlay_place(o['box'])[0] // 0.5 ==
                           broadcast.overlay_place(box)[0] // 0.5 and broadcast.overlay_place(o['box'])[1] // 0.5
                           == broadcast.overlay_place(box)[1] // 0.5 for o in overlays):
                    overlays.append({'kind': 'logo', 'text': '(a picture logo)', 'box': box,
                                     'spans': [(round(start, 2), round(end, 2))], 'share': 1.0})
        except Exception:
            pass
        faces = None
        try:
            picked = paths[::max(1, len(paths) // 6)][:6]
            faces = detection.detect_faces(picked, models.face_model(), min_score=0.85)
        except Exception:
            faces = None
        quality = source_quality(path, start, end, samples, faces, overlays)
        return {'overlays': overlays, 'quality': quality, 'step': step, 'note': note}
    finally:
        shutil.rmtree(work, ignore_errors=True)


def _faces(path, start, end):
    """Faces found in FACE_SAMPLES frames between start and end (where faces are, not who they are)."""
    return analyse(path, start, end)[0]


def content_region(path, start, end, width, height):
    """(x, y, w, h) of the moving picture when the video is laid out in a static template, else None."""
    import numpy
    work = tempfile.mkdtemp(prefix='cuttings-content-')
    try:
        frames = []
        for frame in project_videos.sample_frames(path, start, end, work, width=320, count=16):
            with imaging.open_image(frame) as picture:
                frames.append(numpy.asarray(picture.convert('L')))
        return framing.content_box(frames, width, height)
    finally:
        shutil.rmtree(work, ignore_errors=True)


def encode_blurred(path, start, length, filters, width, height, rate, sound, out):
    """Cut with every face blurred: ffmpeg decodes the frames, OpenCV blurs the faces it finds in each,
    ffmpeg encodes them with the sound of the same part. Returns (frames, frames with a face found)."""
    try:
        import numpy
        model = models.face_model()
        blur = face_blur.FaceBlur(model, width, height)
    except ImportError:
        raise ToolError('blur_faces needs OpenCV: pip install opencv-python-headless (included in cuttings).')
    except Exception as e:
        raise ToolError('Could not get the face detection model: %s.' % failures.plain_error(e))
    limits = sandbox.media_limits(300 + length * 60) if resource is not None else None
    work = tempfile.mkdtemp(prefix='cuttings-blur-')
    errors = [open(os.path.join(work, name), 'w+') for name in ('decode.log', 'encode.log')]
    decoder = subprocess.Popen(
        ['ffmpeg', '-v', 'error', '-protocol_whitelist', 'file', '-ss', '%.3f' % start, '-i', 'file:' + path,
         '-t', '%.3f' % length, '-vf', ','.join(filters + ['fps=%s' % rate]), '-f', 'rawvideo', '-pix_fmt', 'bgr24',
         'pipe:1'], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=errors[0], preexec_fn=limits)
    encoder = subprocess.Popen(
        ['ffmpeg', '-v', 'error', '-y', '-protocol_whitelist', 'pipe', '-f', 'rawvideo', '-pix_fmt', 'bgr24',
         '-s', '%dx%d' % (width, height), '-r', rate, '-i', 'pipe:0', '-protocol_whitelist', 'file',
         '-ss', '%.3f' % start, '-t', '%.3f' % length, '-i', 'file:' + path, '-map', '0:v']
        + (['-map', '1:a:0?', '-c:a', 'aac', '-b:a', '192k'] if sound else ['-an']) + project_videos.video_encoder()
        + ['-movflags', '+faststart', '-f', 'mp4', 'file:' + out],
        stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=errors[1], preexec_fn=limits)
    deadline = _time.time() + 120 + length * 30
    size = width * height * 3
    try:
        while True:
            data = decoder.stdout.read(size)
            if len(data) < size:
                break
            frame = numpy.frombuffer(data, numpy.uint8).reshape((height, width, 3)).copy()
            encoder.stdin.write(blur(frame).tobytes())
            if _time.time() > deadline:
                raise ToolError('Blurring took too long; cut a shorter clip.')
        encoder.stdin.close()
        encoder.wait(timeout=max(60, length * 5))
        decoder.wait(timeout=30)
        if encoder.returncode != 0 or blur.frames == 0:
            errors[1].seek(0)
            errors[0].seek(0)
            raise ToolError('Could not cut the clip: %s' % ((errors[1].read() + errors[0].read()).strip()[-300:] or 'no frames'))
        return blur.frames, blur.frames_with_faces
    finally:
        for process in (decoder, encoder):
            if process.poll() is None:
                process.kill()
        for handle in errors:
            handle.close()
        shutil.rmtree(work, ignore_errors=True)
