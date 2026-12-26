"""What a video is before it is downloaded: the sizes its site offers, the one a download would take, the
file size, whether it has sound - from the site's own information (yt-dlp), without downloading."""
from cuttings.mcp_server import formatting, metadata, picture_queries, result_store, safety, state
from cuttings.media import video_formats

FORMAT = 'bv*+ba/b'


def _has_picture(form):
    return form.get('vcodec') not in (None, 'none') and bool(form.get('height'))


def summary(info, max_height):
    """{'width', 'height', 'resolution': the shorter side a download at max_height would take, 'offered':
    the shorter sides the site lists, 'size_mb' (None when the site does not say), 'size_exact': bool,
    'sound': True | False | None (not said), 'seconds', 'duration', 'title', 'channel', 'published',
    'license', 'thumbnail_url', 'sizes': what a download weighs at each height the site offers
    (video_formats.per_height: height, size_mb, exact, codec, fps, codecs)} from yt-dlp's information."""
    info = info or {}
    taken = info.get('requested_formats') or [info]
    picture = next((f for f in taken if _has_picture(f)), None) or {}
    sizes = [f.get('filesize') or f.get('filesize_approx') for f in taken]
    total = sum(sizes) if sizes and all(sizes) else info.get('filesize') or info.get('filesize_approx')
    sounds = [f.get('acodec') for f in taken]
    listed = [f.get('acodec') for f in info.get('formats') or []]
    if any(a not in (None, 'none') for a in sounds):
        sound = True
    elif listed and all(a == 'none' for a in listed) or (sounds and all(a == 'none' for a in sounds)):
        sound = False
    else:
        sound = None
    width, height = picture.get('width'), picture.get('height')
    meta = metadata.video_meta(info)
    seconds = info.get('duration')
    return {'width': width, 'height': height, 'resolution': min(width or height or 0, height or 0) or None,
            'offered': sorted(set(min(f.get('width') or f['height'], f['height'])
                                  for f in info.get('formats') or [] if _has_picture(f))),
            'asked': max_height, 'size_mb': round(total / 1e6, 1) if total else None,
            'size_exact': bool(sizes and all(f.get('filesize') for f in taken)),
            'sizes': video_formats.per_height(info), 'sound': sound, 'seconds': seconds, 'duration': formatting.clock(seconds) if seconds else None,
            'title': meta['title'], 'channel': meta['channel'], 'published': meta['published'],
            'license': meta['license'], 'platform': meta['platform'], 'thumbnail_url': info.get('thumbnail')}


def read(record, max_height):
    """summary() of the video of a result, read from its site (no download); the record keeps it as
    'details', and gets the site's own thumbnail (larger than the search's) and what it lacked."""
    import yt_dlp
    url = record['url']
    problem = safety.url_problem(url)
    if problem:
        raise ValueError(problem)
    options = {'quiet': True, 'no_warnings': True, 'skip_download': True, 'noplaylist': True, 'format': FORMAT,
               'format_sort': ['res:%d' % max_height], 'proxy': state.session.download_proxy() or None}
    with yt_dlp.YoutubeDL(options) as ydl:
        found = summary(ydl.extract_info(url, download=False), max_height)
    record['details'] = dict((k, v) for k, v in found.items() if k not in ('title', 'channel', 'thumbnail_url'))
    for key in ('channel', 'duration', 'published'):
        if found.get(key) and not record.get(key):
            record[key] = found[key]
    if found.get('title') and len(found['title']) > len(record.get('title') or ''):
        record['title'] = formatting.short(found['title'], 300)
    picture = picture_queries.thumbnail(found.get('thumbnail_url'))
    if picture is not None:
        record['thumbnail_url'] = found['thumbnail_url']
        result_store.save_thumbnail(record, picture)
    return found


def line(found):
    size = ('%s%.0f MB' % ('' if found['size_exact'] else 'about ', found['size_mb'])) if found.get('size_mb') \
        else 'size not said by the site'
    sound = {True: 'with sound', False: 'NO SOUND', None: 'sound not said'}[found.get('sound')]
    shape = '%dx%d' % (found['width'], found['height']) if found.get('width') and found.get('height') else 'size not said'
    offered = found.get('offered') or []
    more = ''
    if offered and found.get('resolution') and offered[-1] > found['resolution']:
        more = '; the site has up to %dp (max_height=%d)' % (offered[-1], offered[-1])
    elif offered and found.get('resolution') and found['resolution'] < found['asked']:
        more = '; the largest the site has (asked for %dp)' % found['asked']
    return '%s (%sp%s), %s, %s, %s' % (shape, found.get('resolution') or '?', more, size, sound,
                                       found.get('duration') or 'length not said')


def sizes_line(found):
    """'at each height: 360p 259 MB (AV1), 720p about 509 MB (AV1), ...' or None when the site says no size."""
    rows = [row for row in found.get('sizes') or [] if row.get('size_mb')]
    if len(rows) < 2:
        return None
    return 'a download at each height (max_height): ' + ', '.join(
        '%dp %s%.0f MB%s' % (row['height'], '' if row['exact'] else 'about ', row['size_mb'],
                             ' (%s)' % row['codec'] if row.get('codec') else '') for row in rows)
