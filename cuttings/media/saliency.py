"""Where the eye goes in a picture when there is no face to go by: a box around what stands out.

Spectral residual (Hou and Zhang, 2007): what is unusual in the picture's spectrum. It needs no model, runs
on a 64 px copy, and says where something stands out - not what it is."""

SIDE = 64
MASS = 0.9            # the box holds this share of what stands out
MIN_CONTRAST = 4.0    # a picture with less spread of grey than this is flat: no subject is given


def subject_box(grey):
    """(x, y, w, h) as fractions (origin top left) around what stands out in grey (a 2-D array), or None for
    a flat picture."""
    import numpy
    picture = numpy.asarray(grey, dtype=numpy.float32)
    if picture.ndim != 2 or min(picture.shape) < 8 or picture.std() < MIN_CONTRAST:
        return None
    rows = numpy.linspace(0, picture.shape[0] - 1, SIDE).astype(int)
    columns = numpy.linspace(0, picture.shape[1] - 1, SIDE).astype(int)
    small = _smooth(picture)[rows][:, columns]
    spectrum = numpy.fft.fft2(small)
    size = numpy.log(numpy.abs(spectrum) + 1e-6)
    residual = size - _box(size, 1)
    shown = numpy.abs(numpy.fft.ifft2(numpy.exp(residual + 1j * numpy.angle(spectrum)))) ** 2
    shown = _box(_box(shown, 2), 2)
    shown = numpy.where(shown > 2.0 * shown.mean(), shown, 0.0)
    if shown.sum() <= 0:
        return None
    left, right = _span(shown.sum(axis=0))
    top, bottom = _span(shown.sum(axis=1))
    return (left / float(SIDE), top / float(SIDE), (right - left) / float(SIDE), (bottom - top) / float(SIDE))


def _span(mass):
    """The (first, last + 1) cells holding the middle MASS of a row of weights."""
    import numpy
    total = numpy.cumsum(mass) / mass.sum()
    first = int(numpy.searchsorted(total, (1 - MASS) / 2.0))
    last = int(numpy.searchsorted(total, 1 - (1 - MASS) / 2.0))
    return max(0, first), min(len(mass), max(last + 1, first + 1))


def _box(values, radius):
    """values averaged over a square of side 2 * radius + 1 (edges repeated)."""
    import numpy
    padded = numpy.pad(values, radius, mode='edge')
    out = numpy.zeros_like(values, dtype=numpy.float64)
    for dy in range(2 * radius + 1):
        for dx in range(2 * radius + 1):
            out += padded[dy:dy + values.shape[0], dx:dx + values.shape[1]]
    return out / float((2 * radius + 1) ** 2)


def _smooth(picture):
    """A light blur before the picture is sampled down, so one bright pixel does not stand for its area."""
    radius = max(1, min(picture.shape) // (SIDE * 2))
    return _box(picture, min(radius, 4))
