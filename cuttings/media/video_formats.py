"""What a video weighs before it is downloaded: the size of the files a download would take, and the size at
each height the site offers - from the formats the site lists (yt-dlp's information), no network."""

CODECS = (('av01', 'AV1'), ('vp09', 'VP9'), ('vp9', 'VP9'), ('hev1', 'H.265'), ('hvc1', 'H.265'), ('avc1', 'H.264'),
          ('h264', 'H.264'), ('vp8', 'VP8'))
PREFERRED = ('AV1', 'VP9', 'H.265', 'H.264', 'VP8')        # yt-dlp's own order among formats of one size


def has_picture(form):
    return form.get('vcodec') not in (None, 'none') and bool(form.get('height'))


def has_sound(form):
    return form.get('acodec') not in (None, 'none')


def codec(form):
    """'AV1', 'VP9', 'H.264'... of a format's picture; the site's own word when it is none of the usual."""
    name = (form.get('vcodec') or '').lower()
    return next((plain for start, plain in CODECS if name.startswith(start)), name.split('.')[0] or None)


def shorter_side(form):
    return min(form.get('width') or form['height'], form['height'])


def size(form, seconds=None):
    """(bytes, exact) of one format: the size the site states, else its estimate, else bit rate x length;
    (None, False) when the site says none of them."""
    if form.get('filesize'):
        return int(form['filesize']), True
    if form.get('filesize_approx'):
        return int(form['filesize_approx']), False
    if form.get('tbr') and seconds:
        return int(form['tbr'] * 125 * seconds), False
    return None, False


def taken(info):
    """{'bytes', 'exact', 'streams', 'height'} of what a download of info takes (its requested formats: the
    picture and the sound together); bytes None when the size of one of them is not said."""
    parts = info.get('requested_formats') or [info]
    sizes = [size(form, info.get('duration')) for form in parts]
    picture = next((form for form in parts if has_picture(form)), None)
    known = all(found for found, _ in sizes)
    return {'bytes': sum(found for found, _ in sizes) if known else None,
            'exact': known and all(exact for _, exact in sizes), 'streams': len(parts),
            'height': shorter_side(picture) if picture else None}


def order(height):
    """The order a download at max_height=height gives a site's formats, best last - as yt-dlp sorts them:
    the site's own preference (a lesser copy is marked down), the largest size up to height (else the
    smallest above), the site's quality mark, more frames a second, HDR, the preferred codec, the larger
    file. (yt-dlp's own sorter is not used: it keeps its settings for all downloads at once, so asking it
    about another height would change the order of a download that is running.)"""
    def key(form):
        side = shorter_side(form)
        rank = PREFERRED.index(codec(form)) if codec(form) in PREFERRED else len(PREFERRED)
        preference = form.get('preference')
        return (-1 if preference is None else preference, side <= height, side if side <= height else -side,
                form.get('quality') or -1, form.get('fps') or 0, form.get('dynamic_range') not in (None, 'SDR'),
                -rank, form.get('filesize') or form.get('filesize_approx') or form.get('tbr') or 0)
    return key


def per_height(info):
    """[{'height': shorter side, 'size_mb', 'exact', 'codec', 'fps', 'codecs': {'H.264': MB, ...}}] for each
    size the site offers, smallest first: what a download at that max_height would take (its picture and the
    sound), and what the other codecs at that size weigh. A size whose weight is not said has size_mb None."""
    forms = [form for form in info.get('formats') or [] if has_picture(form)]
    seconds = info.get('duration')
    sounds = [form for form in info.get('requested_formats') or [] if not has_picture(form) and has_sound(form)]
    sound = sounds[0] if sounds else None

    def whole(form):
        found, exact = size(form, seconds)
        if found is None or has_sound(form) or sound is None:
            return found, exact
        more, also = size(sound, seconds)
        return (found + more, exact and also) if more else (None, False)

    rows = []
    for height in sorted(set(shorter_side(form) for form in forms)):
        best = max(forms, key=order(height))
        found, exact = whole(best)
        others = {}
        for form in forms:
            weight = whole(form)[0]
            if shorter_side(form) == height and weight and codec(form):
                others[codec(form)] = max(others.get(codec(form), 0), round(weight / 1e6, 1))
        rows.append({'height': height, 'size_mb': round(found / 1e6, 1) if found else None, 'exact': exact,
                     'codec': codec(best), 'fps': best.get('fps'), 'codecs': others})
    return rows


def part_share(part, seconds):
    """The share of a video that a part (start, end) of it is: 1 for the whole or an unknown length."""
    if not part or not seconds:
        return 1.0
    start, end = part
    return max(0.0, min(end if end is not None else seconds, seconds) - min(start or 0, seconds)) / float(seconds)


def fitting(rows, limit_mb, below):
    """The largest height under `below` whose download weighs at most limit_mb, or None."""
    fit = [row for row in rows if row['height'] < below and row['size_mb'] and row['size_mb'] <= limit_mb]
    return fit[-1] if fit else None
