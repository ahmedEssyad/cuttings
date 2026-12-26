"""Broadcast overlays: cues, logos, tickers and captions burned into a video."""

import difflib
import re

from cuttings.media import detection, timed_words


# ------------------------------------------------------------------ broadcast overlays and source quality
# Words a broadcast lays over its picture for a while: "UP NEXT", "LIVE", "BREAKING"... (several languages).
OVERLAY_CUES = re.compile(
    r'(?<![\w])(up next|next up|coming up|live( now| coverage)?|breaking( news)?|just in|developing( story)?|'
    r'exclusive|watch (live|now|more)|subscribe|on air|en direct|à suivre|a suivre|derni[eè]re minute|'
    r'alerte info|en vivo|en directo|[uú]ltima hora|a continuaci[oó]n|eilmeldung|gleich|in k[uü]rze|'
    r'عاجل|مباشر|بث مباشر|التالي|الآن)(?![\w])', re.I)
OVERLAY_KINDS = {'cue': 'a broadcast cue', 'logo': 'a channel logo', 'ticker': 'a ticker or graphics strip',
                 'caption': 'a caption or name label'}
TEMPORARY_KINDS = ('cue', 'ticker', 'caption')   # what a clean range avoids (a logo is there all along)


def overlay_place(box):
    x, y, w, h = box
    cx, cy = x + w / 2.0, y + h / 2.0
    corner = (cx < 0.2 or cx > 0.8) and (cy < 0.2 or cy > 0.8)
    band = cy >= 0.86
    return cx, cy, corner, band


def _letters(text):
    return sum(1 for c in text or '' if c.isalnum())


def broadcast_overlays(samples, step):
    """Text a broadcast lays over the picture, from text read in sampled frames.
    samples: [(time, [{'text', 'box': (x, y, w, h) as fractions, 'confidence'}])], step: seconds between
    samples. Text read at the same place across samples is one track (a corner or the bottom strip by its
    place alone: a logo is read differently each time, a ticker's words change). Kinds: 'cue' ("UP NEXT",
    "LIVE", "BREAKING" anywhere), 'logo' (short text in a corner seen in most samples), 'ticker' (text in the
    bottom strip: tickers, timelines, graphics), 'caption' (a lower line: subtitles, name labels).
    Text in the scene (a backdrop, a sign) is none of these and is left out.
    Returns [{'kind', 'text', 'box', 'spans': [(start, end)], 'share'}], the earliest first."""
    tracks = []
    count = max(1, len(samples))
    for moment, lines in samples:
        for line in lines or []:
            text = re.sub(r'\s+', ' ', str(line.get('text') or '')).strip()
            box = tuple(float(v) for v in (line.get('box') or (0, 0, 0, 0)))
            if _letters(text) < 2 or (line.get('confidence') or 0) < 0.3 or box[2] <= 0 or box[3] <= 0:
                continue
            cx, cy, corner, band = overlay_place(box)
            folded = timed_words.fold(text)
            for track in tracks:
                tx, ty = track['centre']
                near = abs(cx - tx) < (0.08 if corner else 0.06) and abs(cy - ty) < 0.05
                if not near and band and track['band'] and abs(cy - ty) < 0.04:
                    near = True   # one strip, its words anywhere along it
                if not near:
                    continue
                if corner or band or difflib.SequenceMatcher(None, folded, track['folded']).ratio() >= 0.6:
                    break
            else:
                track = {'centre': (cx, cy), 'folded': folded, 'band': band, 'corner': corner, 'texts': {},
                         'times': [], 'box': box}
                tracks.append(track)
            track['texts'][text] = track['texts'].get(text, 0) + (line.get('confidence') or 0.5)
            if moment not in track['times']:
                track['times'].append(moment)
            x0, y0 = min(track['box'][0], box[0]), min(track['box'][1], box[1])
            x1 = max(track['box'][0] + track['box'][2], box[0] + box[2])
            y1 = max(track['box'][1] + track['box'][3], box[1] + box[3])
            track['box'] = (x0, y0, x1 - x0, y1 - y0)
    found = []
    for track in tracks:
        texts = sorted(track['texts'], key=lambda t: -track['texts'][t])
        text = ' / '.join(texts[:3]) if track['band'] else texts[0]
        share = len(track['times']) / float(count)
        x, y, w, h = track['box']
        # mostly the same words (read a little differently each time), and no number that changes: a logo,
        # not a changing graphic (a clock, a score, telemetry)
        main = timed_words.fold(texts[0])
        similar = sum(w for t, w in track['texts'].items()
                      if difflib.SequenceMatcher(None, timed_words.fold(t), main).ratio() >= 0.6)
        numbers = set(re.sub(r'\D', '', t) for t in texts) - {''}
        steady = similar >= 0.6 * sum(track['texts'].values()) and len(numbers) <= 1
        if any(OVERLAY_CUES.search(t) for t in texts):
            kind = 'cue'
        elif track['band'] and len(track['times']) >= 2 and not (track['corner'] and steady):
            kind = 'ticker'
        elif track['corner'] and len(track['times']) >= 2 and not steady:
            kind = 'ticker'   # a corner graphic whose words change: a clock, a score, telemetry
        elif track['corner'] and len(texts[0].split()) <= 3 and (share >= 0.5 or len(track['times']) >= 3):
            kind = 'logo'
        elif track['band'] and len(track['times']) >= 2:
            kind = 'ticker'
        elif y + h / 2.0 >= detection.CAPTION_TOP and h <= detection.CAPTION_MAX_HEIGHT and not track['corner'] and len(track['times']) >= 2:
            kind = 'caption'
        else:
            continue
        times = sorted(track['times'])
        spans, first, last = [], times[0], times[0]
        for moment in times[1:]:
            if moment - last > step * 1.6:
                spans.append((first, last))
                first = moment
            last = moment
        spans.append((first, last))
        spans = [(max(0.0, a - step / 2.0), b + step / 2.0) for a, b in spans]
        found.append({'kind': kind, 'text': text[:80], 'box': tuple(round(v, 3) for v in track['box']),
                      'spans': [(round(a, 2), round(b, 2)) for a, b in spans], 'share': round(share, 2)})
    found.sort(key=lambda o: o['spans'][0][0])
    return found


def static_marks(frames, motion=4.0):
    """A logo that is a picture rather than words: in a corner, sharp edges that stay still while the rest
    of the picture moves. frames: same-size greyscale numpy arrays. Returns [(x, y, w, h)] as fractions."""
    import numpy
    if len(frames) < 4:
        return []
    stack = numpy.stack([f.astype(numpy.float32) for f in frames])
    still = stack.std(axis=0) < motion
    if still.mean() > 0.6:   # the whole picture is still: a still camera, nothing to tell apart
        return []
    mean = stack.mean(axis=0)
    edges = numpy.zeros_like(mean)
    edges[1:-1, 1:-1] = numpy.abs(mean[2:, 1:-1] - mean[:-2, 1:-1]) + numpy.abs(mean[1:-1, 2:] - mean[1:-1, :-2])
    marked = still & (edges > 40)
    height, width = marked.shape
    centre = marked[int(height * 0.3):int(height * 0.7), int(width * 0.3):int(width * 0.7)].mean()
    found = []
    for top, left in ((0, 0), (0, 1), (1, 0), (1, 1)):
        y0, y1 = (0, int(height * 0.2)) if not top else (int(height * 0.8), height)
        x0, x1 = (0, int(width * 0.22)) if not left else (int(width * 0.78), width)
        part = marked[y0:y1, x0:x1]
        if part.mean() < max(0.02, centre * 4):
            continue
        rows, columns = numpy.nonzero(part)
        bx0, bx1 = x0 + columns.min(), x0 + columns.max() + 1
        by0, by1 = y0 + rows.min(), y0 + rows.max() + 1
        found.append((round(bx0 / float(width), 3), round(by0 / float(height), 3),
                      round((bx1 - bx0) / float(width), 3), round((by1 - by0) / float(height), 3)))
    return found


def clean_ranges(overlays, start, end, kinds=TEMPORARY_KINDS, shortest=0.5):
    """The parts of start..end without any overlay of these kinds, the longest first: [(start, end)]."""
    busy = sorted((max(start, a), min(end, b)) for o in overlays if o['kind'] in kinds for a, b in o['spans']
                  if b > start and a < end)
    free, at = [], start
    for a, b in busy:
        if a - at >= shortest:
            free.append((round(at, 2), round(a, 2)))
        at = max(at, b)
    if end - at >= shortest:
        free.append((round(at, 2), round(end, 2)))
    return sorted(free, key=lambda r: r[0] - r[1])


def overlay_line(overlay, offset=0.0, clock=None):
    """'"UP NEXT" (a broadcast cue) at the left, 3.5-5.5 s' for a reply."""
    clock = clock or (lambda t: '%.1f s' % t)
    x, y, w, h = overlay['box']
    cx, cy = x + w / 2, y + h / 2
    where = ('top' if cy < 0.33 else 'bottom' if cy > 0.67 else 'middle') + \
        ('-left' if cx < 0.33 else '-right' if cx > 0.67 else '')
    spans = ', '.join('%s-%s' % (clock(a + offset), clock(b + offset)) for a, b in overlay['spans'][:4])
    return '"%s" (%s) %s, %s' % (overlay['text'], OVERLAY_KINDS[overlay['kind']], where, spans)


# what a credit or a watermark burned into a still picture reads like
PICTURE_MARKS = re.compile(r'©|\(c\)|(?<!\w)@\w{3,}|\bwww\.|\.(?:com|org|net|fr|de|co\.uk)\b|\b(?:shutterstock|getty ?images|'
                           r'alamy|istock|adobe ?stock|dreamstime|depositphotos|reuters|afp|ap photo)\b', re.I)


def picture_overlays(lines):
    """Text laid over a still picture, from the text read in it ([{'text', 'box', 'confidence'}]): 'watermark'
    (a credit, a handle, a site or stock agency's name, wherever it is), 'logo' (a few words in a corner),
    'caption' (a line in the bottom strip). Text in the scene is none of these. Each one may be cropped away:
    [{'kind', 'text', 'box', 'can_cut': True}]."""
    found = []
    for line in lines or []:
        text = re.sub(r'\s+', ' ', str(line.get('text') or '')).strip()
        box = tuple(float(v) for v in (line.get('box') or (0, 0, 0, 0)))
        if _letters(text) < 2 or (line.get('confidence') or 0) < 0.3 or box[2] <= 0 or box[3] <= 0:
            continue
        _, _, corner, band = overlay_place(box)
        kind = ('watermark' if PICTURE_MARKS.search(text) else
                'logo' if corner and len(text.split()) <= 4 and box[3] <= 0.12 else
                'caption' if band and box[3] <= 0.12 else None)
        if kind:
            found.append({'kind': kind, 'text': text[:80], 'box': [round(v, 4) for v in box], 'can_cut': True})
    return found
