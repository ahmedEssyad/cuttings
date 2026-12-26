"""A source's real detail, video-call look, and short pieces for fast edits."""


def detail_size(frames, steps=(0.75, 0.5, 0.375, 0.25), keep=0.3):
    """The real detail in frames, as a share of their size: 1.0 when the picture holds detail at full size,
    0.33 for a video blown up three times (360p inside a 1080p file). For each step, the frame is shrunk and
    enlarged again: the detail lost, against what shrinking to an eighth loses, says whether the frame had
    detail at that size. frames: greyscale numpy arrays at the video's own size. Returns the share (median
    over the frames), or None when the frames are too flat to tell (a black screen, a plain card)."""
    import cv2
    import numpy
    shares = []
    for frame in frames:
        picture = frame.astype(numpy.float32)
        height, width = picture.shape[:2]
        if min(height, width) < 64:
            continue

        def lost(factor):
            small = cv2.resize(picture, (max(8, int(width * factor)), max(8, int(height * factor))),
                               interpolation=cv2.INTER_AREA)
            back = cv2.resize(small, (width, height), interpolation=cv2.INTER_CUBIC)
            return float(numpy.sqrt(numpy.mean((picture - back) ** 2)))
        whole = lost(0.125)
        if whole < 2.0:
            continue
        share = 1.0
        for factor in steps:
            if lost(factor) / whole <= keep:
                share = factor
            else:
                break
        shares.append(share)
    if not shares:
        return None
    shares.sort()
    return shares[len(shares) // 2]


def call_like(faces_per_frame, frames=None, detail=None, short_side=None):
    """Whether footage looks like a webcam or a video call, from where faces are and how still the picture
    is: (label or None, reasons). A grid of faces in separate tiles is a video call; one face, front on,
    filling much of a still picture with little real detail is a webcam. Nobody is identified."""
    import numpy
    reasons = []
    frames_with = [f for f in faces_per_frame or [] if f]
    if not frames_with or len(frames_with) < max(2, len(faces_per_frame) // 2):
        return None, reasons
    tiles = 0
    for found in frames_with:
        if len(found) >= 2:
            sizes = sorted(face[2] for face in found)
            rows = sorted(round(face[1] * 2) for face in found)
            columns = sorted(round(face[0] * 2) for face in found)
            if sizes[-1] < sizes[0] * 1.6 and (len(set(columns)) > 1 or len(set(rows)) > 1):
                tiles += 1
    still = None
    if frames is not None and len(frames) >= 3:
        stack = numpy.stack([f.astype(numpy.float32) for f in frames])
        still = float((stack.std(axis=0) < 6).mean())
    real = (detail or 1.0) * (short_side or 1080)
    if tiles >= max(2, len(frames_with) * 0.6):
        reasons.append('faces of similar size side by side in most frames (tiles)')
        if still is not None and still > 0.6:
            reasons.append('the picture around them stays still')
        return 'video call (several people in tiles), likely', reasons
    single = [found for found in frames_with if len(found) == 1]
    if len(single) < len(frames_with) * 0.8:
        return None, reasons
    width = numpy.median([found[0][2] for found in single])
    centre = numpy.median([abs(found[0][0] - 0.5) for found in single])
    if width >= 0.14 and centre <= 0.2:
        reasons.append('one face, front on, %d%% of the width' % round(width * 100))
    if still is not None and still > 0.7:
        reasons.append('the camera and background do not move (%d%% of the picture still)' % round(still * 100))
    if real <= 560:
        reasons.append('little real detail (about %dp)' % round(real))
    if len(reasons) >= 3:
        return 'webcam or video call, likely', reasons
    if len(reasons) == 2 and real <= 560:
        return 'webcam or video call, possible', reasons
    return None, reasons


def quality_text(quality):
    """One line about a source's quality for a reply."""
    if not quality:
        return ''
    parts = ['%sx%s file' % (quality.get('width'), quality.get('height'))]
    if quality.get('real_detail'):
        parts.append('real detail about %dp%s' % (quality['real_detail'],
                                                  ' (blown up: it will look soft)' if quality.get('upscaled') else ''))
    if quality.get('call'):
        parts.append('%s: %s' % (quality['call'], '; '.join(quality.get('call_reasons') or [])))
    if quality.get('overlays'):
        parts.append('burned-in overlays: %s' % ', '.join(quality['overlays']))
    elif quality.get('overlays') == []:
        parts.append('no burned-in overlays seen')
    return '; '.join(parts)


def short_pieces(duration, cuts, avoid=(), count=12, length=1.5, shortest=1.0, every=12.0):
    """1-2 second pieces of a video for a fast edit: the middle of each shot between cuts (a long shot gives
    one piece every `every` seconds), never across a cut or an overlay span in avoid. Returns [(start, end)],
    spread over the whole video when there are more than count."""
    edges = [0.0] + sorted(t for t in cuts or [] if 0 < t < duration) + [duration]
    pieces = []
    for a, b in zip(edges, edges[1:]):
        a, b = a + 0.2, b - 0.2  # away from the cut itself (a dissolve's frames)
        if b - a < shortest:
            continue
        size = min(length, b - a)
        slots = max(1, int((b - a) // every))
        for k in range(slots):
            middle = a + (b - a) * (k + 0.5) / slots
            pieces.append((round(max(a, middle - size / 2), 2), round(min(b, middle + size / 2), 2)))
    pieces = [p for p in pieces if not any(p[0] < y and x < p[1] for x, y in avoid or ())]
    if len(pieces) > count:
        pick = [pieces[int(i * len(pieces) / float(count))] for i in range(count)]
        pieces = pick
    return pieces
