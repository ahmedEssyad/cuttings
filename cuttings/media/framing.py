"""Reframing a video: aspect, subjects, the crop that keeps faces in and text out."""

import re

from cuttings.media import detection


# ------------------------------------------------------------------ crops
def parse_aspect(aspect):
    """(w, h) from '9:16', '16x10', '1:1'; None for 'original'."""
    text = str(aspect or 'original').strip().lower()
    if text in ('original', 'source', 'none', ''):
        return None
    found = re.match(r'^(\d+(?:\.\d+)?)\s*[:x/]\s*(\d+(?:\.\d+)?)$', text)
    if not found or float(found.group(1)) <= 0 or float(found.group(2)) <= 0:
        raise ValueError('aspect must be original or W:H such as 9:16, 16:10, 1:1, 4:5')
    w, h = float(found.group(1)), float(found.group(2))
    if not 0.2 <= w / h <= 5:
        raise ValueError('aspect %s is too extreme' % aspect)
    return w, h


def _even(value):
    return max(2, int(value) // 2 * 2)


def people(faces):
    """Faces of the sampled frames grouped into people: a face close to where a person was seen in other
    frames is the same person. Returns [{'frames', 'cx', 'cy', 'w', 'h', 'area'}] (median position and
    size as fractions of the frame, 'area': the face area summed over the frames - big and present)."""
    groups = []
    for index, frame in enumerate(faces or []):
        for cx, cy, w, h, score in frame:
            best = None
            for group in groups:
                if index in group['seen']:
                    continue
                gx, gy = group['points'][-1][:2]
                if abs(gx - cx) < max(0.12, 1.5 * w) and abs(gy - cy) < max(0.12, 1.5 * h):
                    best = group
                    break
            if best is None:
                best = {'seen': set(), 'points': []}
                groups.append(best)
            best['seen'].add(index)
            best['points'].append((cx, cy, w, h))
    result = []
    for group in groups:
        middle = lambda values: sorted(values)[len(values) // 2]
        points = group['points']
        result.append({'frames': len(group['seen']), 'cx': middle([p[0] for p in points]),
                       'cy': middle([p[1] for p in points]), 'w': middle([p[2] for p in points]),
                       'h': middle([p[3] for p in points]), 'area': sum(p[2] * p[3] for p in points),
                       'spread': max(p[0] for p in points) - min(p[0] for p in points)})
    return result


def parse_subject(subject):
    """'largest', 'steady', or a position 'x,y' (fractions of the picture, 0-1) -> the same or (x, y)."""
    text = str(subject or 'largest').strip().lower()
    if text in ('largest', 'steady'):
        return text
    found = re.match(r'^(0?\.\d+|0|1(?:\.0+)?)\s*,\s*(0?\.\d+|0|1(?:\.0+)?)$', text)
    if not found:
        raise ValueError("subject must be 'largest', 'steady' or a position 'x,y' such as 0.7,0.4")
    return float(found.group(1)), float(found.group(2))


def plan_crop(width, height, aspect, crop='center', faces=None, subject='largest', region=None, text=None):
    """The crop for aspect: {'w', 'h', 'x', 'y', 'note'} in source pixels (even sizes, for H.264).
    crop: 'center', 'left', 'right', 'top', 'bottom', 'auto-face' or 'auto-content'. faces: per sampled
    frame a list of (cx, cy, w, h, score), fractions of the frame. subject: which person auto-face follows
    - 'largest' (the most face over the frames: big and present), 'steady' (on screen the longest) or
    (x, y). region: (x, y, w, h) in pixels - the moving picture inside a template, cropped to first.
    aspect None keeps the region's shape. text: per sampled frame the text boxes found (detect_text) -
    the crop is then placed, and if needed made smaller, to keep burned-in captions out of it."""
    rx, ry, rw, rh = region or (0, 0, width, height)
    rw, rh = _even(rw), _even(rh)
    ratio = aspect[0] / aspect[1] if aspect else rw / float(rh)
    if rw / rh > ratio:                    # wider than wanted: cut the sides
        cw, ch = _even(min(rw, round(rh * ratio))), rh
    else:                                  # taller than wanted: cut top and bottom
        cw, ch = rw, _even(min(rh, round(rw / ratio)))
    # faces in region coordinates (those inside the region only)
    local = [[((f[0] * width - rx) / rw, (f[1] * height - ry) / rh, f[2] * width / rw, f[3] * height / rh, f[4])
              for f in frame if rx <= f[0] * width <= rx + rw and ry <= f[1] * height <= ry + rh]
             for frame in faces or []]
    notes = ['the moving picture inside the template (%dx%d of %dx%d)' % (rw, rh, width, height)] if region else []
    fx, fy, face = 0.5, 0.5, None
    if crop in ('left', 'right', 'top', 'bottom'):
        fx = {'left': 0.0, 'right': 1.0}.get(crop, 0.5)
        fy = {'top': 0.0, 'bottom': 1.0}.get(crop, 0.5)
    elif crop in ('auto-face', 'auto-content') and (cw < rw or ch < rh or crop == 'auto-face'):
        wanted = subject if isinstance(subject, tuple) else None
        found = people(local)
        if wanted:
            fx, fy = (wanted[0] * width - rx) / rw, (wanted[1] * height - ry) / rh
            notes.append('centred on the position %.2f,%.2f' % subject)
        elif found:
            order = (lambda p: (p['frames'], p['area'])) if subject == 'steady' else (lambda p: (p['area'], p['frames']))
            found.sort(key=order, reverse=True)
            face = found[0]
            fx = face['cx']
            # room above the head: the face's centre at about 38% from the top of the crop
            fy = face['cy'] + (0.5 - 0.38) * ch / rh if ch < rh else 0.5
            notes.append('following the %s face (seen in %d of %d sampled frames)'
                         % ('steadiest' if subject == 'steady' else 'main', face['frames'], len(local)))
            if len(found) > 1:
                notes.append('%d other face(s) seen: subject="steady" or subject="x,y" picks another' % (len(found) - 1))
            if face['spread'] * rw > cw * 0.6 and cw < rw:
                notes.append('the face moves across the picture, so it may leave the crop at times '
                             '(cut shorter clips for those moments)')
        elif crop == 'auto-face':
            notes.append('no face found in the sampled frames: centred instead')
    x = int(min(max(0, fx * rw - cw / 2), rw - cw)) // 2 * 2
    y = int(min(max(0, fy * rh - ch / 2), rh - ch)) // 2 * 2
    if crop in ('left', 'right', 'top', 'bottom'):
        x = 0 if fx == 0.0 else (rw - cw if fx == 1.0 else x)
        y = 0 if fy == 0.0 else (rh - ch if fy == 1.0 else y)
    if face:
        # a close-up: when the whole head can fit, move the crop so that it does (the 38% placement is
        # where it starts, not a reason to cut the hair)
        left, top, right, bottom = face_extent(face, rw, rh)
        if bottom - top <= ch:
            y = int(min(max(y, bottom - ch), top)) // 2 * 2
        if right - left <= cw:
            x = int(min(max(x, right - cw), left)) // 2 * 2
    if text is not None:
        x, y, cw, ch, said = _avoid_text(detection.text_map(text, width, height, region), rw, rh, cw, ch, x, y, face,
                                         fx if crop in ('auto-face', 'auto-content') or isinstance(subject, tuple) else None,
                                         fy)
        notes.append(said)
    if face:
        # say so when the face does not fit: never "centred" on a head the crop cuts off
        left, top, right, bottom = face_extent(face, rw, rh)
        if left < x - 2 or right > x + cw + 2 or top < y - 2 or bottom > y + ch + 2:
            notes.append('WARNING: the face does not fit in the crop (the head is cut at an edge) - try another '
                         'aspect, subject, or a shorter part of the video')
    return {'w': cw, 'h': ch, 'x': x + int(rx) // 2 * 2, 'y': y + int(ry) // 2 * 2, 'note': '; '.join(notes)}


def content_box(frames, width, height, motion=3.0, share=0.02):
    """Where the inner video is, in a video laid out in a template (a title card or a frame around it):
    (x, y, w, h) in pixels of a width x height video, or None when the picture fills (almost) the whole
    frame. frames: same-size greyscale numpy arrays of sampled frames. The box starts where something
    moves, then grows over the parts of the inner video that stay still, up to the template's background
    (still, and of the template's colour)."""
    import numpy
    if len(frames) < 3:
        return None
    stack = numpy.stack([f.astype(numpy.float32) for f in frames])
    still, mean = stack.std(axis=0) <= motion, stack.mean(axis=0)
    moving = ~still
    rows = numpy.where(moving.mean(axis=1) > share)[0]
    cols = numpy.where(moving.mean(axis=0) > share)[0]
    if not len(rows) or not len(cols):
        return None
    small_h, small_w = moving.shape
    border = numpy.concatenate([mean[:3].ravel(), mean[-3:].ravel(), mean[:, :3].ravel(), mean[:, -3:].ravel()])
    template = still & (numpy.abs(mean - numpy.median(border)) < 12)
    y0, y1, x0, x1 = rows[0], rows[-1] + 1, cols[0], cols[-1] + 1
    grown = True
    while grown:
        grown = False
        if y0 > 0 and template[y0 - 1, x0:x1].mean() < 0.5:
            y0, grown = y0 - 1, True
        if y1 < small_h and template[y1, x0:x1].mean() < 0.5:
            y1, grown = y1 + 1, True
        if x0 > 0 and template[y0:y1, x0 - 1].mean() < 0.5:
            x0, grown = x0 - 1, True
        if x1 < small_w and template[y0:y1, x1].mean() < 0.5:
            x1, grown = x1 + 1, True
    fraction = (x1 - x0) * (y1 - y0) / float(small_w * small_h)
    if fraction > 0.92 or fraction < 0.05:
        return None
    scale_x, scale_y = width / float(small_w), height / float(small_h)
    return (int(x0 * scale_x), int(y0 * scale_y), int((x1 - x0) * scale_x), int((y1 - y0) * scale_y))


def face_extent(face, rw, rh):
    """(left, top, right, bottom) in region pixels of a face with room for the hair, limited to the
    picture (a crop cannot hold what is outside the video)."""
    return (max(0.0, (face['cx'] - face['w'] / 2) * rw), max(0.0, (face['cy'] - face['h'] * 0.7) * rh),
            min(float(rw), (face['cx'] + face['w'] / 2) * rw), min(float(rh), (face['cy'] + face['h'] / 2) * rh))


def _avoid_text(grid, rw, rh, cw, ch, x0, y0, face, fx, fy, smallest=0.6):
    """The crop (x, y, w, h in region pixels) that keeps the most burned-in text out: every position, and
    if needed a smaller crop of the same shape (down to `smallest`), scored on the text it contains, the
    face fitting with room above it, staying near the planned framing, and size. Returns also a note."""
    import numpy
    rows, columns = grid.shape
    total = float(grid.sum())
    if total <= 0:
        return x0, y0, cw, ch, 'no burned-in text found'
    integral = numpy.pad(grid.cumsum(0).cumsum(1), ((1, 0), (1, 0)))
    to_cells = lambda px, size, cells: px / float(size) * cells

    def text_in(x, y, w, h):
        l, t = int(to_cells(x, rw, columns)), int(to_cells(y, rh, rows))
        r, b = int(numpy.ceil(to_cells(x + w, rw, columns))), int(numpy.ceil(to_cells(y + h, rh, rows)))
        r, b = min(columns, max(r, l + 1)), min(rows, max(b, t + 1))
        return float(integral[b, r] - integral[t, r] - integral[b, l] + integral[t, l]) / total

    planned = text_in(x0, y0, cw, ch)
    best = None
    for shrink in (1.0, 0.95, 0.9, 0.85, 0.8, 0.75, 0.7, 0.65, 0.6):
        if shrink < smallest:
            break
        w, h = _even(cw * shrink), _even(ch * shrink)
        if w < 64 or h < 64:
            break
        step_x, step_y = max(2, (rw - w) // 48), max(2, (rh - h) // 48)
        for y in list(range(0, rh - h + 1, step_y)) + [rh - h]:
            for x in list(range(0, rw - w + 1, step_x)) + [rw - w]:
                inside = text_in(x, y, w, h)
                # any text left in counts on its own: half a name in the picture looks worse than a
                # slightly smaller crop
                score = 6.0 * inside + (0.6 if inside > 0.01 else 0.0) + (1.0 - shrink) * 1.5
                if face:
                    left, top, right, bottom = face_extent(face, rw, rh)
                    if left < x - 1 or right > x + w + 1 or top < y - 1 or bottom > y + h + 1:
                        score += 10.0  # the face must fit
                    score += 1.5 * abs((face['cx'] * rw - x) / w - 0.5)
                    score += 1.0 * abs((face['cy'] * rh - y) / h - 0.38) if h < rh else 0
                elif fx is not None:
                    score += 1.5 * abs((fx * rw - x) / w - 0.5) + abs((fy * rh - y) / h - 0.5)
                else:
                    score += 0.6 * (abs(x + w / 2 - (x0 + cw / 2)) / rw + abs(y + h / 2 - (y0 + ch / 2)) / rh)
                if best is None or score < best[0]:
                    best = (score, x, y, w, h)
    _, x, y, w, h = best
    kept = text_in(x, y, w, h)
    inside = numpy.zeros_like(grid)
    l, t = int(to_cells(x, rw, columns)), int(to_cells(y, rh, rows))
    r, b = int(numpy.ceil(to_cells(x + w, rw, columns))), int(numpy.ceil(to_cells(y + h, rh, rows)))
    inside[t:b, l:r] = 1
    left_out, still_in = detection.text_places(grid * (1 - inside)), detection.text_places(grid[t:b, l:r])  # where, in the clip
    if planned <= 0.02:
        note = 'no burned-in text in the crop'
    else:
        note = 'burned-in text kept out: %d%% of it' % round(100 * (1 - kept)) + (' (%s)' % left_out if left_out else '')
        if w < cw:
            note += '; the crop was made %d%% smaller to leave it out' % round(100 * (1 - w / float(cw)))
        if kept > 0.02:
            note += '; some text is still in the crop%s' % (' (%s)' % still_in if still_in else '')
    return x - (x % 2), y - (y % 2), w, h, note
