"""Small text and time helpers shared by the tools."""

import os
import re

from cuttings.mcp_server import state


def shorten(name, limit):
    """name cut to at most limit characters at a word boundary (not in the middle of a word)."""
    name = name.strip()
    if len(name) <= limit:
        return name
    head = name[:limit + 1]
    at = max(head.rfind(' '), head.rfind('_'), head.rfind('-'))
    cut = head[:at].rstrip(' -_,.;:') if at > 0 else ''
    return cut if len(cut) >= limit // 2 else name[:limit].rstrip()


def clock(seconds):
    seconds = int(round(seconds))
    return '%d:%02d:%02d' % (seconds // 3600, seconds // 60 % 60, seconds % 60) if seconds >= 3600 \
        else '%d:%02d' % (seconds // 60, seconds % 60)


def short(text, limit):
    text = re.sub(r'\s+', ' ', text or '').strip()
    return text if len(text) <= limit else text[:limit - 1] + '\u2026'


def words(text):
    return set(word for word in re.findall(r'\w+', (text or '').lower()) if len(word) > 3)


def stem(path, limit):
    return shorten(state.session.images.sanitize_filename(os.path.splitext(os.path.basename(path))[0]), limit) or 'video'


def file_clock(seconds):
    """1m03s, for file names (no colons)."""
    seconds = int(seconds)
    return '%dh%02dm%02ds' % (seconds // 3600, seconds // 60 % 60, seconds % 60) if seconds >= 3600 \
        else '%dm%02ds' % (seconds // 60, seconds % 60)


def clock_tenths(seconds):
    tenths = int(round(seconds * 10))
    minutes, rest = divmod(tenths, 600)
    if minutes >= 60:
        return '%d:%02d:%04.1f' % (minutes // 60, minutes % 60, rest / 10.0)
    return '%d:%04.1f' % (minutes, rest / 10.0)


def duration_seconds(duration):
    parts = [p for p in str(duration or '').split(':') if p.isdigit()]
    if not parts:
        return None
    total = 0
    for part in parts:
        total = total * 60 + int(part)
    return total
