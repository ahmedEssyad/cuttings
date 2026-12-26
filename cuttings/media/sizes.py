"""Edit sizes and the source height a video should be fetched at."""

import re


# Usual sizes of an edit for each aspect, to warn when a clip is smaller (it will be enlarged and soft).
EDIT_SIZES = {(9, 16): (1080, 1920), (16, 9): (1920, 1080), (16, 10): (1920, 1200), (1, 1): (1080, 1080),
              (4, 5): (1080, 1350), (4, 3): (1440, 1080)}


def size_warning(width, height, aspect, target=None, have=None, best=None):
    """A warning when the clip is smaller than the edit it is for (target 'WxH', or the usual size).
    have: the shorter side of the video file; best: the largest the video site offers (None: unknown) -
    to advise a bigger download only when there is one."""
    wanted = None
    if target:
        found = re.match(r'^(\d{2,5})\s*[x:]\s*(\d{2,5})$', str(target).strip().lower())
        if not found:
            raise ValueError('target must be like 1920x1200')
        wanted = int(found.group(1)), int(found.group(2))
    elif aspect:
        wanted = EDIT_SIZES.get((int(aspect[0]), int(aspect[1]))) if aspect[0] == int(aspect[0]) else None
    if not wanted or (width >= wanted[0] * 0.98 and height >= wanted[1] * 0.98):
        return ''
    factor = max(wanted[0] / float(width), wanted[1] / float(height))
    text = 'the clip is %dx%d, smaller than a %dx%d edit: it will be enlarged %.1fx and look soft - ' % (
        width, height, wanted[0], wanted[1], factor)
    if best and have and best > have * 1.05:
        return text + 'download the video again at max_height=%d (the site has %dp; this file is %dp)' % (best, best, have)
    if best and have:
        return text + ('the video is already at the largest size the site offers (%dp): a wider crop '
                       '(avoid_text=False, another aspect) or another source would be sharper' % best)
    if have:
        step = next((s for s in VIDEO_STEPS if s >= have * factor * 0.98), VIDEO_STEPS[-1])
        if step > have:
            return text + ('if the site has a larger version, download it again at max_height=%d (this file is %dp; '
                           'refresh_manifest records the largest size the site offers)' % (step, have))
        return text + 'this file is already %dp: a wider crop (avoid_text=False, another aspect) is sharper' % have
    return text + ('if the site has a larger version, download it again at a higher max_height (e.g. 2160); '
                   'refresh_manifest records the largest size the site offers')


VIDEO_STEPS = (360, 480, 720, 1080, 1440, 2160)
CROP_MARGIN = 1.25   # avoid_text and reframing take up to a fifth of the picture away


def source_height_for(edit, source_aspect=16 / 9.0):
    """The video size (shorter side, a usual step: 1080, 1440, 2160) a landscape source needs so that clips
    cut from it fill an edit of edit=(width, height) without being enlarged, leaving room for a crop."""
    width, height = edit
    if width >= height:
        needed = height if width / float(height) <= source_aspect else width / source_aspect
    else:
        needed = height   # a vertical edit is cut from the full height of a landscape video
    needed *= CROP_MARGIN
    return next((s for s in VIDEO_STEPS if s >= needed * 0.98), VIDEO_STEPS[-1])


def parse_size(text):
    """(width, height) from '1920x1200' (ValueError otherwise)."""
    found = re.match(r'^(\d{2,5})\s*[x:×]\s*(\d{2,5})$', str(text or '').strip().lower())
    if not found:
        raise ValueError('an edit size looks like 1920x1200')
    return int(found.group(1)), int(found.group(2))
