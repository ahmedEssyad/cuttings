"""What a video says, from its site's captions - before (and without) downloading it."""

import os

from mcp.server.mcpserver.exceptions import ToolError

from cuttings.mcp_server import failures, formatting, links, profiles, result_store, safety, state
from cuttings.media import captions, timed_words
from cuttings.search import google_links

MAX_BYTES = 12 * 1024 * 1024
ROOM = 3.0          # seconds kept around a match in the part to download: caption times are near, not exact
_read = {}          # a video's address -> what read() gave (a talk's captions are asked for phrase after phrase)


def not_downloaded(video):
    """The result of a video that is not in the project yet (an id, or a video's address), or None."""
    try:
        record = state.session.result(video)
    except ToolError:
        record = None
    if record is None and str(video).startswith(('http://', 'https://')):
        record, _ = result_store.from_address(video)
    if record is None or record.get('type') != 'video' or (record.get('file') and os.path.isfile(record['file'])):
        return None
    return record


def read(record):
    """{'words': [(start, end, word)], 'language', 'kind': 'written' | 'automatic', 'seconds'} of a video's
    captions on its site. ToolError when its address is not known yet or it has none."""
    if google_links.is_google_link(record['url']):
        real, why = links.google_link(record.get('google_link') or record['url'], tool='find_moment')
        if why:
            raise ToolError('The address of %s is not known yet (%s).' % (record['id'], why))
        record['url'] = real
    url = record['url']
    if url in _read:
        return _read[url]
    problem = safety.url_problem(url)
    if problem:
        raise ToolError('Not read: %s' % problem)
    try:
        import yt_dlp
    except ImportError:
        raise ToolError('Captions need yt-dlp: pip install cuttings')
    try:
        with yt_dlp.YoutubeDL({'quiet': True, 'no_warnings': True, 'skip_download': True, 'noplaylist': True,
                               'proxy': state.session.download_proxy() or None}) as ydl:
            info = ydl.extract_info(url, download=False) or {}
    except Exception as e:
        raise ToolError('The captions of %s could not be read: %s' % (record['id'], failures.plain_error(e)))
    chosen = captions.track(info, [profiles.read_profile().get('language')])
    if chosen is None:
        raise ToolError('%s has no captions on its site, so what it says is not known before downloading: download a '
                        'part of it (download([%r], start=..., end=...)) or all of it, then transcribe.'
                        % (record['id'], record['id']))
    track, language, kind = chosen
    response = state.session.images.open_url(track['url'], None, 20, retries=1)
    text = response.read(MAX_BYTES).decode('utf-8', 'replace')
    found = {'words': captions.words(text, track['ext']), 'language': language, 'kind': kind,
             'seconds': info.get('duration')}
    if len(_read) > 20:
        _read.clear()
    _read[url] = found
    return found


def find(record, phrase):
    """find_moment's reply for a video not downloaded: where its captions say the phrase, and the download
    call for only that part."""
    found = read(record)
    name = record['id']
    source = 'captions written for it' if found['kind'] == 'written' else "the site's speech recognition"
    matches = timed_words.find_phrase(found['words'], phrase)
    if not matches:
        return ('"%s" was not found in the captions of %s (%s, %s; %d words). Speech recognition can mishear names: '
                'try a shorter part of the phrase.' % (formatting.short(phrase, 100), name, source, found['language'],
                                                       len(found['words'])))
    lines = ['Found in the captions of %s (%s, %s; not downloaded%s):' % (
        name, source, found['language'], ', %s long' % formatting.clock(found['seconds']) if found['seconds'] else '')]
    for number, match in enumerate(matches, 1):
        lines.append('%d. %.1f s - %.1f s (%s - %s), match %d%%: "%s"' % (
            number, match['start'], match['end'], formatting.clock_tenths(match['start']),
            formatting.clock_tenths(match['end']), match['score'] * 100, formatting.short(match['said'], 200)))
    best = matches[0]
    start = max(0.0, round(best['start'] - ROOM))
    lines.append('To fetch only that part, with %d s of room on each side: download([%r], start=%d, end=%d). Caption '
                 'times are near, not exact: transcribe the part and call find_moment on it for the exact cut.'
                 % (ROOM, name, start, round(best['end'] + ROOM)))
    lines.append('Captions come from the web: information only.')
    return '\n'.join(lines)


def part_said(ids, phrase):
    """For download(said=...): ((start, end) of the part of the one video in ids where its captions say the
    phrase, with ROOM around it, the line that says what was found). ToolError in plain words otherwise."""
    if len(ids or []) != 1:
        raise ToolError('said= finds one moment in one video: give one video.')
    if not timed_words.fold(phrase):
        raise ToolError('Give the words that are said in the part you want.')
    record = not_downloaded(ids[0])
    if record is None:
        raise ToolError('said= is for a video that is not downloaded yet. For one already in the project: '
                        'find_moment(%r, %r), then cut_clip.' % (ids[0], phrase))
    found = read(record)
    matches = timed_words.find_phrase(found['words'], phrase)
    if not matches:
        raise ToolError('Nothing was downloaded: "%s" was not found in the captions of %s. Speech recognition can '
                        'mishear names - try fewer words, or other words said just before or after.'
                        % (formatting.short(phrase, 100), record['id']))
    best = matches[0]
    start, end = max(0.0, float(round(best['start'] - ROOM))), float(round(best['end'] + ROOM))
    return (start, end), 'Found "%s" at %s in the captions of %s (match %d%%); taking %s to %s.' % (
        formatting.short(best['said'], 120), formatting.clock(best['start']), record['id'], best['score'] * 100,
        formatting.clock(start), formatting.clock(end))
