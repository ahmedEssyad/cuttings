"""Transcripts: words with times, lines, SRT, finding a phrase."""

import difflib
import re
import unicodedata


def words_from_whisper(data):
    """[(start, end, word)] in seconds from whisper.cpp's JSON (-ml 1 -sow: one word per segment).
    Markers such as [BLANK_AUDIO] or [Music] are left out."""
    words = []
    for segment in data.get('transcription') or []:
        text = (segment.get('text') or '').strip()
        offsets = segment.get('offsets') or {}
        if not text or re.match(r'^\[.*\]$', text):
            continue
        start, end = offsets.get('from', 0) / 1000.0, offsets.get('to', 0) / 1000.0
        if words and not re.match(r'^\w', text, re.UNICODE) and len(text) <= 2:
            # punctuation split off on its own: attach it to the word before
            s, e, w = words[-1]
            words[-1] = (s, max(e, end), w + text)
            continue
        words.append((start, max(start, end), text))
    return words


def made_up(words):
    """Why whisper's words are not speech (it writes something on music or noise: repeated signs, one word over
    and over), or ''. Used when no voice activity model ran."""
    texts = [w for _, _, w in words]
    if len(texts) < 6:
        return ''
    lettered = sum(1 for t in texts if any(unicodedata.category(c).startswith('L') for c in t))
    if lettered < 0.5 * len(texts):
        return 'most of its "words" hold no letter (signs repeated)'
    folded = [fold(t) for t in texts]
    if len(texts) >= 12 and len(set(folded)) <= max(2, 0.15 * len(texts)):
        return 'the same few words repeated (%d words, %d different)' % (len(texts), len(set(folded)))
    return ''


def group_lines(words, max_words=14, max_chars=90, pause=0.7):
    """Words grouped into readable lines with start and end times: a new line after a pause, after the end
    of a sentence, or when the line is long."""
    lines, current = [], []
    for index, (start, end, word) in enumerate(words):
        if current:
            gap = start - current[-1][1]
            sentence_ended = re.search(r'[.!?؟。]["\')\]]?$', current[-1][2]) and len(current) >= 4
            length = sum(len(w) + 1 for _, _, w in current)
            if gap > pause or sentence_ended or len(current) >= max_words or length + len(word) > max_chars:
                lines.append(current)
                current = []
        current.append((start, end, word))
    if current:
        lines.append(current)
    return [{'start': round(line[0][0], 2), 'end': round(line[-1][1], 2), 'text': ' '.join(w for _, _, w in line)}
            for line in lines]


def srt_time(seconds):
    milliseconds = int(round(seconds * 1000))
    return '%02d:%02d:%02d,%03d' % (milliseconds // 3600000, milliseconds // 60000 % 60,
                                    milliseconds // 1000 % 60, milliseconds % 1000)


def to_srt(lines):
    return '\n'.join('%d\n%s --> %s\n%s\n' % (number, srt_time(line['start']), srt_time(line['end']), line['text'])
                     for number, line in enumerate(lines, 1))


# ------------------------------------------------------------------ finding a phrase
def fold(text):
    """Lower case, accents and punctuation removed, so "Jensen, Jensen!" matches "jensen jensen"."""
    text = unicodedata.normalize('NFKD', text or '')
    text = ''.join(c for c in text if not unicodedata.combining(c))
    text = text.replace('’', "'").replace("'", '').lower()
    return ' '.join(re.findall(r'\w+', text, re.UNICODE))


def find_phrase(words, phrase, limit=3, threshold=0.65):
    """Places where phrase is said: [{'start', 'end', 'score', 'said'}], best first, not overlapping.
    Tolerant: a misheard, missing or extra word still matches (score is the similarity, 0-1)."""
    wanted = fold(phrase).split()
    if not wanted or not words:
        return []
    target, wanted_set = ' '.join(wanted), set(wanted)
    folded = [fold(word) for _, _, word in words]
    candidates = []
    n = len(wanted)
    for size in range(max(1, n - 1), n + 3):
        for first in range(0, max(1, len(words) - size + 1)):
            window = [w for w in folded[first:first + size] if w]
            if not window:
                continue
            shared = len(wanted_set.intersection(' '.join(window).split()))
            if shared < max(1, n // 3):
                continue
            score = difflib.SequenceMatcher(None, target, ' '.join(window)).ratio()
            if score >= threshold:
                candidates.append((score, first, first + size - 1))
    found = []
    for score, first, last in sorted(candidates, key=lambda c: (-c[0], c[2] - c[1])):
        if any(not (last < f or first > l) for _, f, l in found):
            continue
        found.append((score, first, last))
        if len(found) == limit:
            break
    return [{'start': words[first][0], 'end': words[last][1], 'score': round(score, 2),
             'said': ' '.join(w for _, _, w in words[first:last + 1])}
            for score, first, last in sorted(found, key=lambda f: -f[0])]


def parse_time(value):
    """Seconds from 83.5, '83.5', '1:23.5' or '0:01:23'."""
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value).strip()
    if not re.match(r'^\d+(:\d{1,2}){0,2}(\.\d+)?$', text):
        raise ValueError('not a time: %r (use seconds or m:ss)' % value)
    seconds = 0.0
    for part in text.split(':'):
        seconds = seconds * 60 + float(part)
    return seconds
