"""video_frames."""

import os

from mcp.server.mcpserver import Image
from mcp.server.mcpserver.exceptions import ToolError

from cuttings.mcp_server import (
    app, config, formatting, privacy, project_videos, sandbox, state, transcripts)
from cuttings.media import mentions


@app.server.tool(structured_output=False)
def video_frames(video: str, count: int = 6, start: float = 0, end: float | None = None) -> list:
    """See inside a downloaded video (an id vid-... after download, or a file in the projects folder):
    count frames (1-12) evenly spaced between start and end (seconds; default the whole video), as a
    contact sheet labelled with their times. Use it to pick moments for the edit. Needs ffmpeg."""
    path = project_videos.video_path(video, 'video_frames')
    duration, container = sandbox.probe_video(path)
    start = min(max(0.0, float(start or 0)), duration)
    end = duration if end is None else min(max(start, float(end)), duration)
    if end - start < 0.1:
        raise ToolError('The video is %s long; choose start and end inside it.' % formatting.clock(duration))
    count = min(max(1, int(count)), config.MAX_FRAMES)
    times = [start + (end - start) * (i + 0.5) / count for i in range(count)]
    folder = state.session.project_dir(os.path.join('frames', formatting.stem(path, 60)))
    # tenths of a second, as cut_clip takes them: two frames 0.4 s apart are not both "2:00"
    tiles = project_videos.grab_frames(path, times, folder, precise=True)
    if not tiles:
        raise ToolError('No frames could be read from %s.' % path)
    text = '%d frames of %s (%s long), at %s (cut_clip takes these times, or seconds: %s)\nSaved in %s' % (
        len(tiles), os.path.basename(path), formatting.clock(duration), ', '.join(label for label, _ in tiles),
        ', '.join('%.1f' % t for t in times[:len(tiles)]), folder)
    text += ''.join('\n' + line for line in _video_warnings(path, start, end))
    # vertical videos (shorts, reels) get tall tiles, so the frames are not shrunk into narrow strips
    return [text, Image(data=project_videos.frames_sheet(tiles), format='jpeg')]


def _video_warnings(path, start, end):
    """Lines warning that someone on the do-not-show list is named in the video: in its title or channel
    (manifest), or said between start and end (transcript). Names only: faces are not recognised."""
    people = privacy.listed_people()
    if not people:
        return []
    lines = []
    entry = next((e for e in state.session.manifest() if e.get('file') and os.path.realpath(e['file']) == path), {})
    named = mentions.mentions(' '.join(str(entry.get(k) or '') for k in ('title', 'channel', 'query')), people)
    for name in sorted(named):
        lines.append('Do-not-show: %s is named in the title of this video - look at the frames for them' % name)
    transcript = transcripts.load_transcript(path)
    if transcript:
        words = [tuple(w) for w in transcript.get('words') or [] if start - 5 <= w[0] <= end + 5]
        for name, moments in sorted(mentions.mention_times(words, people).items()):
            lines.append('Do-not-show: %s is named at %s - look at the frames around then'
                         % (name, ', '.join(formatting.clock(t) for t in moments[:20])))
    elif not lines:
        lines.append('Do-not-show list: no transcript of this video yet (transcribe it to check whether a listed '
                     'person is named; faces are not recognised)')
    return lines
