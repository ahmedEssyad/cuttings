"""A video's size against the limit, known before any byte is fetched; and a part of a video."""

import math

from cuttings.mcp_server import formatting
from cuttings.media import timed_words, video_formats


def part_of(start, end):
    """(start, end) in seconds from what a caller gave (seconds, 'm:ss', 'h:mm:ss'), end None = to the
    video's end; None when neither is given. ValueError says what is wrong."""
    if start is None and end is None:
        return None
    first = timed_words.parse_time(start) if start is not None else 0.0
    last = timed_words.parse_time(end) if end is not None else None
    if last is not None and last <= first:
        raise ValueError('end (%s) must be after start (%s)' % (end, start if start is not None else 0))
    return first, last


def part_text(part, seconds=None):
    """'1:00:00-1:00:20' for a part."""
    last = part[1] if part[1] is not None else seconds
    return '%s-%s' % (formatting.clock(part[0]), formatting.clock(last) if last is not None else 'the end')


def covers(entry, part):
    """A manifest entry's part holds the part asked for."""
    have = entry.get('part') or {}
    if 'start' not in have:
        return False
    return have['start'] <= part[0] + 0.05 and (
        have.get('end') is None or (part[1] is not None and part[1] <= have['end'] + 0.05))


def check(item, record, max_size_mb, part, expected):
    """before(info, ydl) for a download: fills expected {'bytes', 'streams'} (for the progress note), and
    when the files the download takes weigh more than max_size_mb returns the refusal as a sentence and
    records it on the record ('not_saved': reason 'too_large', size_mb, limit_mb, height, sizes, and 'fit':
    the largest smaller size that is within the limit - the caller takes that one instead) - nothing is
    fetched. A size the site does not say passes: the download itself is then watched."""
    def before(info, ydl):
        got = video_formats.taken(info)
        seconds = info.get('duration')
        share = video_formats.part_share(part, seconds)
        expected.update(bytes=got['bytes'] * share if got['bytes'] else None, streams=1 if part else got['streams'],
                        seconds=seconds)
        if not got['bytes'] or got['bytes'] * share <= max_size_mb * 1e6:
            return None
        size_mb = got['bytes'] * share / 1e6
        rows = video_formats.per_height(info)
        for row in rows:
            if row['size_mb'] and share < 1:
                row.update(size_mb=round(row['size_mb'] * share, 1), exact=False,
                           codecs=dict((name, round(mb * share, 1)) for name, mb in row['codecs'].items()))
        exact = got['exact'] and share == 1
        record['not_saved'] = {'reason': 'too_large', 'size_mb': round(size_mb, 1), 'size_exact': exact,
                               'limit_mb': max_size_mb, 'height': got['height'], 'sizes': rows,
                               'fit': video_formats.fitting(rows, max_size_mb, got['height'] or 0),
                               'part': {'start': part[0], 'end': part[1]} if part else None}
        return refusal(record['not_saved'], seconds)
    return before


def raised(size_mb):
    """A limit that lets a file of size_mb through, as a round number."""
    return int(math.ceil(size_mb * 1.05 / 100.0) * 100)


def refusal(facts, seconds=None):
    """The sentence for a video over the limit when no smaller size fits either, in plain words."""
    part = (facts['part']['start'], facts['part']['end']) if facts.get('part') else None
    what = 'that part (%s) is about' % part_text(part, seconds) if part else 'it is' if facts['size_exact'] else 'it is about'
    other = 'take a shorter part' if part else "take only a part of it (start and end, or said='words spoken in it')"
    return ('not saved - too big: %s %.0f MB at %sp, the limit is %d MB, and no smaller size of it fits. Nothing was '
            'downloaded. Raise the limit (max_size_mb=%d), or %s.' % (
                what, facts['size_mb'], facts['height'] or '?', facts['limit_mb'], raised(facts['size_mb']), other))


def fitted_text(fitted):
    """What is said when a smaller size was taken because the size asked for is over the limit."""
    return ('at %dp: the %sp version is %.0f MB, more than the %d MB limit. For %sp, raise the limit: max_size_mb=%d'
            % (fitted['height'], fitted['asked_height'], fitted['asked_mb'], fitted['limit_mb'], fitted['asked_height'],
               raised(fitted['asked_mb'])))


def length(seconds):
    """'12 seconds', '3 minutes 20 seconds' - a length in words."""
    seconds = int(round(seconds))
    minutes, rest = divmod(seconds, 60)
    said = (['%d minute%s' % (minutes, '' if minutes == 1 else 's')] if minutes else []) + \
        (['%d second%s' % (rest, '' if rest == 1 else 's')] if rest or not minutes else [])
    return ' '.join(said)
