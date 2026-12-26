"""Whether a larger copy of a picture holds more detail than ours, or is the same picture enlarged.

A pixel count says nothing: sites serve enlarged copies. An enlargement has almost nothing in the fine
detail our size cannot hold (frequencies above our size's limit); a real larger picture does. Measured
(30 Nov 2026, a sharp photo at 1.5-3 times our side, JPEG 60-90): real 0.25-0.44 of what an ideal picture
would hold there, enlargements (Lanczos, bicubic, bilinear, also sharpened afterwards) at most 0.16. Under
1.4 times the two overlap, so nothing is concluded; a soft larger picture also counts as "no more detail"."""
import math

MIN_SIDE_GAIN = 1.4     # times our side from which more detail can be told from an enlargement
REAL_SHARE = 0.2        # share of an ideal picture's fine detail from which the copy holds more than ours
WINDOW = 2048           # the middle of the copy that is measured (cropping keeps its detail as it is)


def more_detail(larger, times):
    """{'verdict': 'more detail' | 'enlarged' | 'too close' | 'unclear', 'times', 'share': fine detail found
    against an ideal picture's} for a PIL picture showing our view at times our side (provenance.scale)."""
    import numpy
    if times < MIN_SIDE_GAIN:
        return {'verdict': 'too close', 'times': round(times, 2), 'share': None}
    left, top = max(0, (larger.width - WINDOW) // 2), max(0, (larger.height - WINDOW) // 2)
    middle = larger.convert('L').crop((left, top, min(larger.width, left + WINDOW), min(larger.height, top + WINDOW)))
    picture = numpy.asarray(middle, dtype=numpy.float32)
    height, width = picture.shape
    if min(height, width) < 64 or picture.std() < 2.0:
        return {'verdict': 'unclear', 'times': round(times, 2), 'share': None}     # too small or flat to tell
    picture = (picture - picture.mean()) * numpy.outer(numpy.hanning(height), numpy.hanning(width))
    power = numpy.abs(numpy.fft.fft2(picture)) ** 2
    frequency = numpy.maximum(numpy.abs(numpy.fft.fftfreq(height))[:, None], numpy.abs(numpy.fft.fftfreq(width))[None, :])
    limit = 0.5 / times                       # the finest detail a picture of our size can hold
    below = float(power[(frequency > limit / 2) & (frequency <= limit * 0.95)].sum())
    if below <= 0:
        return {'verdict': 'unclear', 'times': round(times, 2), 'share': None}
    share = float(power[frequency > limit * 1.05].sum()) / below / math.log2(times)
    return {'verdict': 'more detail' if share >= REAL_SHARE else 'enlarged', 'times': round(times, 2),
            'share': round(share, 3)}
