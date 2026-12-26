"""A picture inside a frame: the real picture when bars were added around it - black or flat bars, or a
blurred, enlarged copy of the picture (a 16:9 picture posted as a 9:16 video). Bars inside bars look poor:
with the inner box, an editor can crop back to the real picture.

A bar is found only when all of this holds: both sides have one (top and bottom, or left and right), of about
the same size, each at least MIN_BAR of the frame, each ending at a straight edge all along the boundary, and
both much less detailed than the picture between them. A calm sky above a landscape has one edge, not two."""

MIN_BAR = 0.06            # of the frame's height (or width), each side
SAME_SIZE = 0.25          # the two bars differ by no more than this share of the larger
BAR_DETAIL = 0.35         # a bar's detail is under this share of the picture's
FLAT_SPREAD = 4.0         # grey levels a bar varies by: under this it is flat (black, one colour), else blurred
EDGE_STEP = 4.0           # grey levels the rows on both sides of a boundary differ by, along most of it


def inner_picture(frames):
    """{'box': [x, y, w, h] as fractions (origin top left), 'bars': 'flat' | 'blurred', 'sides': 'top and
    bottom' | 'left and right'} of the real picture inside the frames (2-D grey arrays of one size: a
    picture, or frames of a clip), or None when no bars were added."""
    import numpy
    frames = [numpy.asarray(f, dtype=numpy.float32) for f in frames or [] if f is not None]
    frames = [f for f in frames if f.ndim == 2 and min(f.shape) >= 32]
    if not frames or len({f.shape for f in frames}) != 1:
        return None
    for turned, sides in ((False, 'top and bottom'), (True, 'left and right')):
        stack = [f.T if turned else f for f in frames]
        found = _bars(stack)
        if found:
            start, end, kind = found
            size = float(stack[0].shape[0])
            box = [0.0, start / size, 1.0, (end - start) / size]
            if turned:
                box = [box[1], 0.0, box[3], 1.0]
            return {'box': [round(v, 4) for v in box], 'bars': kind, 'sides': sides}
    return None


def _bars(stack):
    """(first row, last row + 1, kind) of the picture between a top and a bottom bar, or None."""
    import numpy
    height = stack[0].shape[0]
    # how much each row differs from the one two above it, along most of its length (the median over the
    # columns): a pasted picture's edge is a step across the whole width, a horizon or a table is not
    step = numpy.mean([numpy.median(numpy.abs(f[3:] - f[:-3]), axis=1) for f in stack], axis=0)
    usual = float(numpy.median(step))
    first, half = int(MIN_BAR * height), height // 2

    def edge(rows):          # the outermost clear step: a bar ends at the first edge met from the frame's side
        clear = [int(r) for r in rows if step[r] > max(EDGE_STEP, 3.0 * usual)]
        if not clear:
            return None
        row = clear[0]
        while row + 1 < len(step) and abs(row + 1 - clear[0]) <= 3 and step[row + 1] > step[row]:
            row += 1          # a step softened over a few rows: its strongest row
        return row + 2
    top = edge(numpy.arange(max(0, first - 2), int(height * 0.45)))
    bottom = edge(numpy.arange(min(len(step), height - first) - 1, int(height * 0.55), -1))
    if top is None or bottom is None:
        return None
    upper, lower = top, height - bottom
    if min(upper, lower) < first or abs(upper - lower) > SAME_SIZE * max(upper, lower) + 2 or bottom - top < half // 4:
        return None
    detail = numpy.mean([numpy.abs(numpy.diff(f, axis=1)).mean(axis=1) for f in stack], axis=0)   # per row
    inside = float(detail[top + 2:bottom - 2].mean())
    outside = float(numpy.concatenate([detail[:max(1, top - 2)], detail[bottom + 2:]]).mean())
    if inside <= 0.5 or outside > BAR_DETAIL * inside:
        return None
    spread = float(numpy.mean([numpy.concatenate([f[:max(1, top - 2)], f[bottom + 2:]]).std() for f in stack]))
    return top, bottom, 'flat' if spread < FLAT_SPREAD else 'blurred'
