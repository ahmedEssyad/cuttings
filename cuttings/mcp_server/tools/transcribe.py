"""transcribe, find_moment."""

import os
import re
import subprocess

from mcp.server.mcpserver import Image
from mcp.server.mcpserver.exceptions import ToolError

from cuttings.mcp_server import (
    app, formatting, jobs, project_videos, sandbox, state, transcripts, video_captions)
from cuttings.media import timed_words, whisper


@app.server.tool(structured_output=False)
def transcribe(video: str, language: str = 'auto', part: int = 1) -> str:
    """What is said in a downloaded video (vid-... after download, or a file in the projects folder) or in a
    sound file there (mp3, m4a, wav, ogg, flac...: a sound saved from a post, a voice note), as
    lines with their times, e.g. "[1:23] We are thrilled...". Uses whisper.cpp on this computer; nothing
    is uploaded. language: 'auto' (default) or the spoken language (en, fr, ar, ...). Short videos are
    transcribed at once; longer ones start a background job (follow it with job_status, then call
    transcribe again to read it). Saved as .txt, .srt subtitles and .json word times in transcripts/.
    Long transcripts come in parts: call again with part=2, 3, ..."""
    path = project_videos.video_path(video, 'transcribe')
    language = transcripts.whisper_language(language)
    data = transcripts.load_transcript(path, language)
    if data:
        return transcripts.transcript_text(data, part)
    running = state.session.jobs.get(state.session.transcribing.get(path) or '')
    if running is not None and running.state == 'running':
        return 'Already being transcribed as %s (%s). Call job_status(%r).' % (running.id, running.progress, running.id)
    transcripts.check_whisper()
    duration, _ = sandbox.probe_sound(path)
    if duration > transcripts.MAX_TRANSCRIBE_SECONDS:
        raise ToolError('%s is %s long; transcribe takes videos of up to %s (cut_clip a part first).'
                        % (os.path.basename(path), formatting.clock(duration), formatting.clock(transcripts.MAX_TRANSCRIBE_SECONDS)))
    expected = duration * whisper.speed_factor()
    if expected <= transcripts.INLINE_WORK_SECONDS and not state.session.whisper_lock.locked():
        return transcripts.transcript_text(transcripts.transcribe_file(path, language), part)
    job = jobs.start_job([video], transcripts.transcribe_job, path, language, what='transcribe(%r)' % video)
    state.session.transcribing[path] = job.id
    return ('Transcribing %s (%s long) in the background as %s; expected to take about %s on this computer. '
            'Call job_status(%r) to follow it, then transcribe(%r) again to read the transcript.'
            % (os.path.basename(path), formatting.clock(duration), job.id, formatting.clock(max(60, expected)), job.id, video))


def _loudness(path, start, length):
    """Mean loudness (dB) of a part of a video's sound, or None."""
    try:
        result = sandbox.run_media('ffmpeg', ['-ss', '%.2f' % start, '-t', '%.2f' % length, '-i', 'file:' + path, '-vn',
                                      '-af', 'volumedetect', '-v', 'info', '-f', 'null', '-'], timeout=60)
    except (OSError, subprocess.SubprocessError):
        return None
    found = re.search(r'mean_volume: (-?[\d.]+) dB', result.stderr or '')
    return float(found.group(1)) if found else None


def _sound_without_words(path, words, duration, gap=2.0, stretched=2.5, loud=-35.0, most=6):
    """Parts with sound but no words in the transcript - music, a crowd, a chant under a voice: gaps of
    `gap` seconds or more between words (and before the first or after the last), and words whisper
    stretched over `stretched` seconds or more. Only parts louder than `loud` dB. [(start, end, dB)]."""
    spans, previous = [], 0.0
    for start, end, _ in words:
        if start - previous >= gap:
            spans.append((previous, start))
        if end - start >= stretched:
            spans.append((start, end))
        previous = max(previous, end)
    if duration - previous >= gap:
        spans.append((previous, duration))
    found = []
    for start, end in sorted(spans, key=lambda span: span[0] - span[1])[:12]:
        level = _loudness(path, start, end - start)
        if level is not None and level > loud:
            found.append((start, end, level))
    return sorted(found)[:most]


@app.server.tool(structured_output=False)
def find_moment(video: str, phrase: str) -> list:
    """Where a phrase is said in a video that has been transcribed (call transcribe first): the best
    matches with start and end times in seconds (ready for cut_clip) and frames of the best one so you can
    see that moment. Tolerant of punctuation, capitals and a misheard or missing word. When the phrase
    is not in the transcript, it lists the parts that have sound but no words (crowds, chants, music),
    where it may be. For a video that is not downloaded yet (a vid-... id or a video's address) the phrase
    is looked for in the captions on its site, nothing is downloaded, and the reply gives the download call
    for only that part (download(ids, start, end)) - so a few seconds of a long talk do not need the whole
    file."""
    if not timed_words.fold(phrase):
        raise ToolError('Give the words to look for.')
    try:
        path = project_videos.video_path(video, 'find_moment')
    except ToolError:
        record = video_captions.not_downloaded(video)
        if record is None:
            raise
        return [video_captions.find(record, phrase)]
    data = transcripts.load_transcript(path)
    if data is None:
        raise ToolError('%s has not been transcribed yet: call transcribe(%r) first.' % (os.path.basename(path), video))
    words = [tuple(w) for w in data.get('words') or []]
    found = timed_words.find_phrase(words, phrase)
    if not found:
        text = ('"%s" was not found in the transcript of %s. Speech recognition can mishear names: try a shorter '
                'part of the phrase, or read the transcript (transcribe).' % (formatting.short(phrase, 100), os.path.basename(path)))
        quiet = _sound_without_words(path, words, data.get('duration') or (words[-1][1] if words else 0))
        if quiet:
            text += ('\nPossible non-speech moments (sound but no words in the transcript - music, a crowd, chanting '
                     'under a voice); look at them with video_frames(start=..., end=...):\n' + '\n'.join(
                         '  %.1f s - %.1f s (%s - %s), %.0f dB' % (a, b, formatting.clock_tenths(a), formatting.clock_tenths(b), level)
                         for a, b, level in quiet))
        return [text]
    duration = data.get('duration') or found[0]['end']
    lines = ['Found in %s (%s long):' % (os.path.basename(path), formatting.clock(duration))]
    for number, match in enumerate(found, 1):
        lines.append('%d. %.1f s - %.1f s (%s - %s), match %d%%: "%s"' % (
            number, match['start'], match['end'], formatting.clock_tenths(match['start']), formatting.clock_tenths(match['end']),
            match['score'] * 100, formatting.short(match['said'], 200)))
    best = found[0]
    lines.append('To cut the best one with a little room: cut_clip(%r, start=%.1f, end=%.1f)'
                 % (video, max(0.0, best['start'] - 0.4), min(duration, best['end'] + 0.4)))
    times = [best['start'] + 0.1, (best['start'] + best['end']) / 2, max(best['start'], best['end'] - 0.1)]
    folder = state.session.project_dir(os.path.join('frames', formatting.stem(path, 60)))
    tiles = project_videos.grab_frames(path, times, folder, precise=True)
    if not tiles:
        return ['\n'.join(lines)]
    lines.append('Frames of match 1 at %s (saved in %s)' % (', '.join(label for label, _ in tiles), folder))
    return ['\n'.join(lines), Image(data=project_videos.frames_sheet(tiles), format='jpeg')]
