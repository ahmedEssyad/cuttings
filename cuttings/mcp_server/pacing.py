"""Pace: how many shots a script needs and how many usable visuals it has."""

import math
import os

from cuttings.mcp_server import formatting, state
from cuttings.research import story_coverage


def _shot_seconds(settings):
    """How long a shot stays on screen: from the profile's shots_per_minute (the edit's pace), else its
    shot_seconds, else 2.5."""
    try:
        if settings.get('shots_per_minute'):
            return 60.0 / float(settings['shots_per_minute'])
        return float(settings.get('shot_seconds') or 2.5)
    except (TypeError, ValueError, ZeroDivisionError):
        return 2.5


def words_per_second(settings):
    try:
        return float(settings.get('words_per_second') or 2.5)
    except (TypeError, ValueError):
        return 2.5


def pace_text(settings):
    seconds = _shot_seconds(settings)
    return '%.0f shots a minute (a new picture every %.1f s)%s' % (
        60.0 / seconds, seconds, '' if settings.get('shots_per_minute') or settings.get('shot_seconds') else
        ' - the default; set the edit\'s pace with profile(action="set", shots_per_minute=...)')


def line_shots(item, settings):
    text = str(item.get('text') or '').strip()
    if str(item.get('shots') or '').isdigit():
        return int(item['shots'])
    return story_coverage.shots_needed(text, words_per_second(settings), _shot_seconds(settings))


VISUAL_TYPES = ('image', 'video', 'clip', 'headline', 'quote', 'screenshot', 'data', 'logo')


def pace_report(items, settings, entries=None):
    """How many shots the script needs at the profile's pace against the pictures the project has, and where
    more short footage can come from: lines for coverage."""
    entries = state.session.manifest() if entries is None else entries
    words = sum(len(str(i.get('text') or '').split()) for i in items)
    seconds = words / words_per_second(settings)
    need = sum(line_shots(i, settings) for i in items)
    usable = [e for e in entries if e.get('type') in VISUAL_TYPES and e.get('file') and not e.get('replaced_by')
              and os.path.isfile(e['file']) and e.get('theme') != 'dark']
    clips = sum(1 for e in usable if e.get('type') == 'clip')
    long_videos = [e for e in usable if e.get('type') == 'video' and (e.get('duration_seconds') or 0) >= 60]
    lines = ['Pace: the script is about %d s spoken (%d words); at %s it needs %d shots.' % (
        round(seconds), words, pace_text(settings), need)]
    have = len(usable)
    if have >= need:
        lines.append('The project has %d pictures and clips (%d clips): enough for the pace if they fit the lines.' % (have, clips))
    else:
        lines.append('The project has %d pictures and clips (%d clips): %d short of the pace.' % (have, clips, need - have))
        if long_videos:
            each = int(math.ceil((need - have) / float(len(long_videos))))
            lines.append('Short footage: %d long video%s in the project - harvest_moments(<video>, short=%d, cut=True) '
                         'cuts 1-2 s pieces from each: %s' % (
                             len(long_videos), '' if len(long_videos) == 1 else 's', min(40, max(4, each)),
                             ', '.join(formatting.short(os.path.basename(e['file']), 50) for e in long_videos[:6])))
        else:
            lines.append('Short footage: no long video in the project yet - search_videos for the lines\' events, '
                         'download, then harvest_moments(..., short=N, cut=True).')
    return lines, need, have
