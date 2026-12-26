"""Moments in a video: caption openings, quotable lines, loud parts, scenes."""

import re

from cuttings.research import asset_evidence, claim_numbers


def vtt_text(vtt, until=15.0):
    """The words said in the first `until` seconds of a WebVTT subtitle file (duplicate rolling lines removed)."""
    said, last = [], ''
    for block in re.split(r'\n\s*\n', vtt or ''):
        times = re.search(r'(\d+):(\d+):(\d+)[.,](\d+)\s+-->', block)
        if not times:
            continue
        start = int(times.group(1)) * 3600 + int(times.group(2)) * 60 + int(times.group(3))
        if start > until:
            break
        for line in block.splitlines()[1:]:
            line = re.sub(r'<[^>]+>', '', line).strip()
            if line and '-->' not in line and line != last:
                said.append(line)
                last = line
    text = ' '.join(said)
    return re.sub(r'\s+', ' ', text).strip()


# ------------------------------------------------------------------ moments in a video
def quotable(lines, entities=(), limit=8):
    """Transcript lines worth quoting: complete sentences of 6-30 words that give a number or a name."""
    found = []
    for start, end, text in lines:
        words = text.split()
        if not 6 <= len(words) <= 30:
            continue
        score = 0
        if claim_numbers.numbers(text) or re.search(r'\d', text):
            score += 2
        if entities and asset_evidence.found_in(text, entities):
            score += 2
        if re.search(r'[.!?؟]$', text.strip()):
            score += 1
        if score >= 2:
            found.append((score, start, end, text))
    return [(s, e, t) for _, s, e, t in sorted(found, key=lambda x: (-x[0], x[1]))[:limit]]


def loud_moments(loudness, rise=10.0, minimum=1.0):
    """[(start, end, peak)] where the momentary loudness [(t, LUFS)] rises `rise` LU above the median for at
    least `minimum` seconds: applause, cheers, shouting, a crowd."""
    values = sorted(v for _, v in loudness if v > -70)
    if not values:
        return []
    median = values[len(values) // 2]
    found, start, peak = [], None, None
    for t, v in loudness:
        if v >= median + rise:
            start = t if start is None else start
            peak = v if peak is None else max(peak, v)
        elif start is not None:
            if t - start >= minimum:
                found.append((start, t, peak))
            start, peak = None, None
    if start is not None and loudness and loudness[-1][0] - start >= minimum:
        found.append((start, loudness[-1][0], peak))
    return found


def parse_ebur128(output):
    """[(seconds, momentary LUFS)] from ffmpeg's ebur128 filter log."""
    return [(float(t), float(m)) for t, m in re.findall(r't:\s*([\d.]+)\s+TARGET:[^M]*M:\s*(-?[\d.]+|-inf)', output)
            if m != '-inf']


def parse_scenes(output):
    """Times of scene changes from ffmpeg's showinfo log (select='gt(scene,X)')."""
    return [float(t) for t in re.findall(r'pts_time:([\d.]+)', output)]


def spans_of(times, gap):
    """Times grouped into (start, end) runs no further apart than gap."""
    found = []
    for t in sorted(times):
        if found and t - found[-1][1] <= gap:
            found[-1] = (found[-1][0], t)
        else:
            found.append((t, t))
    return found
