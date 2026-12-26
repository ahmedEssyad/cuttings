"""The shapes a cut is rendered in (9:16, 4:5, 1:1, 16:9) and what a picture or clip gives each of them:
how much of it a frame-filling crop keeps, whether the kept part is large enough to stay sharp, and whether
what must not be cut (faces, the subject) fits in it."""

SHAPES = {'9:16': (9, 16), '4:5': (4, 5), '1:1': (1, 1), '16:9': (16, 9)}
# the width of the render of each shape: the part of a picture that is kept must be at least this wide
RENDER_WIDTH = {'9:16': 1080, '4:5': 1080, '1:1': 1080, '16:9': 1920}
KEPT_UNKNOWN = 0.5        # with nothing known of what the picture shows: filling keeps at least this share of it
SQUARE = 1.1              # sides closer than this are a square


def parse(names):
    """['9:16', '16:9'] from a list or 'a, b' text (ValueError for a shape that is not one of SHAPES)."""
    if isinstance(names, str):
        names = names.replace(';', ',').split(',')
    found = []
    for name in names or []:
        name = str(name).strip().lower().replace('x', ':')
        if not name:
            continue
        if name not in SHAPES:
            raise ValueError('shapes are %s' % ', '.join(SHAPES))
        if name not in found:
            found.append(name)
    return found


def of_size(size):
    """The shape a render of size (width, height) has, or None."""
    return next((name for name, (w, h) in SHAPES.items() if abs(size[0] * h - size[1] * w) <= 0.02 * size[0] * h), None)


def orientation(width, height):
    if not width or not height:
        return None
    if height > width * SQUARE:
        return 'portrait'
    return 'landscape' if width > height * SQUARE else 'square'


def is_tall(shape):
    return SHAPES[shape][1] > SHAPES[shape][0]


def kept(width, height, shape):
    """(width, height) of the largest part of a width x height picture that has the shape."""
    w, h = SHAPES[shape]
    if width * h >= height * w:       # the picture is wider than the shape: its sides are cut
        return height * w / float(h), float(height)
    return float(width), width * h / float(w)


def fill(width, height, shape, protect=None):
    """What filling a frame of the shape with the picture does: {'fills': it can, 'share': of the picture
    kept, 'kept_width': px, 'soft': the kept part is narrower than the render, 'why'}. protect: the box
    (x, y, w, h as fractions, origin top left) that must stay whole - faces, the subject; without it a picture
    fills when at least half of it is kept."""
    part = kept(width, height, shape)
    share = part[0] * part[1] / float(width * height)
    soft = part[0] < RENDER_WIDTH[shape] * 0.98
    if protect:
        fits = protect[2] * width <= part[0] * 1.001 and protect[3] * height <= part[1] * 1.001
        why = 'what must stay whole %s the kept part' % ('fits in' if fits else 'is wider or taller than')
    else:
        fits = share >= KEPT_UNKNOWN
        why = '%d%% of the picture is kept' % round(share * 100)
    return {'fills': bool(fits), 'share': round(share, 3), 'kept_width': int(round(part[0])), 'soft': bool(soft),
            'why': why}


def small_for(width, height, shapes, protect=None):
    """Lines saying for which of the shapes the picture is too small to fill the frame sharply."""
    lines = []
    for shape in shapes or []:
        found = fill(width, height, shape, protect)
        if found['fills'] and found['soft']:
            lines.append('%s: filling keeps a part %d px wide, under the %d px of the render (enlarged %.1fx, soft)'
                         % (shape, found['kept_width'], RENDER_WIDTH[shape],
                            RENDER_WIDTH[shape] / float(max(1, found['kept_width']))))
    return lines


def union(boxes):
    """The box (x, y, w, h) holding all the boxes, or None."""
    boxes = [b for b in boxes or [] if b]
    if not boxes:
        return None
    x0, y0 = min(b[0] for b in boxes), min(b[1] for b in boxes)
    x1, y1 = max(b[0] + b[2] for b in boxes), max(b[1] + b[3] for b in boxes)
    return [round(v, 4) for v in (x0, y0, x1 - x0, y1 - y0)]


VERTICAL_VIDEO = ('youtube.com/shorts/', 'tiktok.com/', 'instagram.com/reel', 'facebook.com/reel', 'fb.watch/',
                  'snapchat.com/spotlight')


def vertical_video(url):
    """True for an address that is a vertical video by its kind (a Short, a Reel, a TikTok)."""
    return any(part in (url or '').lower() for part in VERTICAL_VIDEO)


def fills(entry, shape):
    """True when the asset can fill a frame of the shape, False when it would be shown whole, None when its
    size is not known. A clip with a track fills when its subject fits the kept part in every sample (a crop
    can follow it); a capture paired with a phone capture fills tall shapes with that one; else fill()'s rule."""
    if is_tall(shape) and ((entry.get('pair') or {}).get('device') == 'phone' or entry.get('device') == 'phone'):
        return True
    width, height = entry.get('width'), entry.get('height')
    if not (width and height):
        return True if is_tall(shape) and vertical_video(entry.get('url') or entry.get('source_url')) else None
    inner = (entry.get('inner_picture') or {}).get('box')
    if inner:      # the real picture inside added bars is what is framed
        width, height = width * inner[2], height * inner[3]
    boxes = [row['subject'] for row in (entry.get('track') or {}).get('samples') or [] if row.get('subject')]
    if boxes:
        return all(fill(width, height, shape, box)['fills'] for box in boxes)
    return fill(width, height, shape)['fills']
