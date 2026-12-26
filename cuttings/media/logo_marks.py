"""A company's mark (the square symbol) out of a logo, and icons without their background. No network.

A logo is often the mark beside the name (OpenAI's knot, Nvidia's eye, then the word). The mark stands apart:
a gap wider than the spaces between letters, and it is taller than the letters. A logo that is only a word
gives no mark."""

import numpy
from PIL import Image

INK = 40                # alpha above this is the logo
MIN_GAP = 0.08          # a gap between the mark and the name: this share of the ink's height at least
TALLER = 1.15           # the mark is at least this much taller than the name's letters
SQUARE = (0.5, 2.0)     # width / height of a mark
OTHER_COLOUR = 80       # mean colours this far apart (RGB distance): the mark is not a letter of the name


def _alpha(picture):
    rgba = picture.convert('RGBA')
    if rgba.getextrema()[3][0] >= 250:      # no transparency: the logo is what differs from its corner colour
        return _not_background(rgba)
    return rgba.getchannel('A').point(lambda a: 255 if a > INK else 0)


def _not_background(rgba):
    pixels = numpy.asarray(rgba.convert('RGB')).astype(int)
    differs = numpy.abs(pixels - pixels[0, 0]).max(axis=2) >= 24
    return Image.fromarray((differs * 255).astype('uint8'), 'L')


def _runs(profile, gap):
    """[(start, end)] of the stretches where profile has ink, joined across gaps shorter than gap."""
    runs, start, empty = [], None, 0
    for position, value in enumerate(profile):
        if value:
            if start is None:
                start = position
            elif empty >= gap:
                runs.append((start, position - empty))
                start = position
            empty = 0
        elif start is not None:
            empty += 1
    if start is not None:
        runs.append((start, len(profile) - empty))
    return runs


def _colour_gap(picture, whole, ink, first, rest):
    """How far apart the mean colours of the first part (columns first) and the others are (RGB distance)."""
    pixels = numpy.asarray(picture.convert('RGB').crop(whole)).astype(float)

    def mean(start, end):
        chosen = pixels[:, start:end][ink[:, start:end]]
        return chosen.mean(axis=0) if len(chosen) else None
    mark, name = mean(*first), mean(rest[0][0], rest[-1][1])
    return 0.0 if mark is None or name is None else float(numpy.sqrt(((mark - name) ** 2).sum()))


def _box(mask):
    return mask.getbbox()


ICON_SHAPE = (0.75, 1.34)     # a whole logo this close to a square is already a mark (Apple's apple)


def whole_mark(picture):
    """The box of the whole logo when it is itself a mark (nearly square), else None."""
    box = _box(_alpha(picture))
    if box and ICON_SHAPE[0] <= (box[2] - box[0]) / float(max(1, box[3] - box[1])) <= ICON_SHAPE[1]:
        return box
    return None


def cut_mark(picture):
    """The box (left, top, right, bottom) of the logo's mark when the logo is a mark beside (or above) its name,
    else None."""
    mask = _alpha(picture)
    whole = _box(mask)
    if not whole:
        return None
    mask = mask.crop(whole)
    width, height = mask.size
    for along in ('row', 'column'):
        ink = numpy.asarray(mask) > 0
        if along == 'row':      # mark left of the name: columns with ink
            profile = ink.any(axis=0).tolist()
            gap = max(2, int(MIN_GAP * height))
        else:                   # mark above the name: rows with ink
            profile = ink.any(axis=1).tolist()
            gap = max(2, int(MIN_GAP * width * 0.25))
        runs = _runs(profile, gap)
        if len(runs) < 2:
            continue
        first, rest = runs[0], runs[1:]
        if along == 'row':
            part = mask.crop((first[0], 0, first[1], height))
            others = [mask.crop((s, 0, e, height)) for s, e in rest]
        else:
            part = mask.crop((0, first[0], width, first[1]))
            others = [mask.crop((0, s, width, e)) for s, e in rest]
        inner = _box(part)
        if not inner:
            continue
        mark_w, mark_h = inner[2] - inner[0], inner[3] - inner[1]
        if not SQUARE[0] <= mark_w / float(mark_h) <= SQUARE[1]:
            continue
        name_boxes = [_box(o) for o in others if _box(o)]
        if not name_boxes:
            continue
        if along == 'row':
            # taller than every part after it, or another colour than the name (Meta's blue sign, dark word); a
            # first letter set apart ("F ACEBOOK") is as tall as the others and of their colour
            taller = mark_h >= TALLER * max(b[3] - b[1] for b in name_boxes)
            if not taller and _colour_gap(picture, whole, ink, first, rest) < OTHER_COLOUR:
                continue
        else:
            name_w = max(b[2] - b[0] for b in name_boxes)
            if name_w < mark_w:   # a name under a mark is wider than the mark
                continue
        if along == 'row':
            box = (first[0] + inner[0], inner[1], first[0] + inner[2], inner[3])
        else:
            box = (inner[0], first[0] + inner[1], inner[2], first[0] + inner[3])
        return (whole[0] + box[0], whole[1] + box[1], whole[0] + box[2], whole[1] + box[3])
    return None


def clear_background(picture, tolerance=18):
    """The picture with its plain background made transparent (the background touches every edge and is one
    colour: a mark on a white square), or None when it has none (a photo, a gradient, already transparent)."""
    rgba = picture.convert('RGBA')
    if rgba.getextrema()[3][0] < 250:
        return None
    width, height = rgba.size
    edge = [rgba.getpixel((x, y))[:3] for x in range(0, width, max(1, width // 20)) for y in (0, height - 1)]
    edge += [rgba.getpixel((x, y))[:3] for y in range(0, height, max(1, height // 20)) for x in (0, width - 1)]
    ground = edge[0]
    if any(max(abs(p[i] - ground[i]) for i in range(3)) > tolerance for p in edge):
        return None
    out = rgba.copy()
    pixels = out.load()
    seen, todo = set(), [(x, y) for x in range(width) for y in (0, height - 1)] + \
        [(x, y) for y in range(height) for x in (0, width - 1)]
    while todo:     # flood from the edges: a white inside the mark (an eye, a letter's hole) stays
        x, y = todo.pop()
        if (x, y) in seen or not (0 <= x < width and 0 <= y < height):
            continue
        seen.add((x, y))
        p = pixels[x, y]
        distance = max(abs(p[i] - ground[i]) for i in range(3))
        if distance > tolerance:
            if distance < 4 * tolerance:      # the mark's soft edge, mixed with the ground: partly see-through
                pixels[x, y] = (p[0], p[1], p[2], min(p[3], int(255 * (distance - tolerance) / (3.0 * tolerance))))
            continue
        pixels[x, y] = (p[0], p[1], p[2], 0)
        todo += [(x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)]
    if not out.getbbox() or out.getchannel('A').getbbox() is None:
        return None
    return out


def square(picture, margin=0.06):
    """The picture centred on a transparent square, with a small margin."""
    rgba = picture.convert('RGBA')
    box = rgba.getchannel('A').getbbox() or (0, 0) + rgba.size
    rgba = rgba.crop(box)
    side = int(max(rgba.size) * (1 + 2 * margin))
    out = Image.new('RGBA', (side, side), (0, 0, 0, 0))
    out.paste(rgba, ((side - rgba.width) // 2, (side - rgba.height) // 2), rgba)
    return out
