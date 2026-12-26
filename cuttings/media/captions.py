"""A video site's own captions as timed words (start, end, word), like a transcript's - no network."""

import json
import re


def track(info, languages):
    """(the captions file to read: {'url', 'ext'}, its language, 'written' | 'automatic') from yt-dlp's
    information, or None. Captions people wrote come before the site's speech recognition; a language asked
    for, then the video's own, then English, then whatever was written; never a machine translation (the
    automatic list holds the spoken language and translations of it into every other)."""
    spoken = (info.get('language') or '').split('-')[0]
    wanted = [lang.split('-')[0] for lang in list(languages) + [spoken, 'en'] if lang]
    written, automatic = info.get('subtitles') or {}, info.get('automatic_captions') or {}

    def of(tracks, key):
        for ext in ('json3', 'vtt'):
            found = next((t for t in tracks.get(key) or [] if t.get('ext') == ext and t.get('url')), None)
            if found:
                return found
        return None

    for lang in wanted + [key.split('-')[0] for key in written if key != 'live_chat']:
        for key in sorted(k for k in written if k.split('-')[0] == lang):
            if of(written, key):
                return of(written, key), key, 'written'
    for lang in [spoken] if spoken else wanted:
        for key in (lang + '-orig', lang):
            if of(automatic, key):
                return of(automatic, key), lang, 'automatic'
    return None


def _spread(text, start, end):
    """The words of a line with no times of their own, shared evenly over the line's time."""
    said = text.split()
    step = (end - start) / float(len(said)) if said else 0
    return [(round(start + n * step, 2), round(start + (n + 1) * step, 2), word) for n, word in enumerate(said)]


def from_json3(text):
    """Timed words from YouTube's json3 captions: speech recognition times each word; a written line's words
    share the line's time."""
    words = []
    for event in (json.loads(text).get('events') or []):
        start = (event.get('tStartMs') or 0) / 1000.0
        end = start + (event.get('dDurationMs') or 0) / 1000.0
        parts = [(seg.get('utf8') or '', seg.get('tOffsetMs')) for seg in event.get('segs') or []]
        parts = [(said.strip(), offset) for said, offset in parts if said.strip()]
        if not parts:
            continue
        if len(parts) == 1 and not parts[0][1]:
            words += _spread(parts[0][0], start, end)
            continue
        for number, (said, offset) in enumerate(parts):
            first = start + (offset or 0) / 1000.0
            last = start + parts[number + 1][1] / 1000.0 if number + 1 < len(parts) and parts[number + 1][1] else end
            words += _spread(said, first, max(first, last))
    return _in_order(words)


def _seconds(clock):
    seconds = 0.0
    for part in clock.replace(',', '.').split(':'):
        seconds = seconds * 60 + float(part)
    return seconds


def from_vtt(text):
    """Timed words from WebVTT captions: each line's words share its time; a rolling caption's repeated
    lines count once."""
    words, last = [], ''
    for block in re.split(r'\n\s*\n', (text or '').replace('\r', '')):
        times = re.search(r'((?:\d+:)?\d+:\d+[.,]\d+)\s+-->\s+((?:\d+:)?\d+:\d+[.,]\d+)', block)
        if not times:
            continue
        start, end = _seconds(times.group(1)), _seconds(times.group(2))
        lines = [re.sub(r'<[^>]+>', '', line).strip() for line in block[times.end():].splitlines()[1:]]
        lines = [line for line in lines if line and line != last]
        if lines:
            last = lines[-1]
            words += _spread(' '.join(lines), start, end)
    return _in_order(words)


def _in_order(words):
    """Words by start time, none ending after the next one starts (caption lines overlap on screen)."""
    words = sorted(words)
    return [(start, min(end, words[n + 1][0]) if n + 1 < len(words) and words[n + 1][0] > start else end, word)
            for n, (start, end, word) in enumerate(words)]


def words(text, ext):
    return from_json3(text) if ext == 'json3' else from_vtt(text)
