"""Transcripts with word times, made by whisper.cpp one at a time."""

import io
import json
import os
import shutil
import tempfile
import time as _time

from mcp.server.mcpserver.exceptions import ToolError

from cuttings.mcp_server import config, formatting, jobs, privacy, safety, sandbox, state
from cuttings.media import mentions, models, timed_words, whisper
from cuttings.search import google_params


# ------------------------------------------------------------------ transcripts, moments, clips, credits
MAX_TRANSCRIBE_SECONDS = 3 * 3600
INLINE_WORK_SECONDS = 45      # transcriptions expected to take longer run as a background job


def whisper_language(language):
    """'auto', or the code whisper uses for a language code or name (Google's iw/zh-CN become he/zh)."""
    if not language or str(language).strip().lower() == 'auto':
        return 'auto'
    try:
        code = google_params.language_code(str(language))
    except ValueError as e:
        raise ToolError(str(e))
    code = code.split('-')[0].lower()
    return {'iw': 'he', 'jw': 'jw'}.get(code, code)


def _transcript_base(path, project=None):
    return os.path.join(state.session.project_dir('transcripts', project=project), formatting.stem(path, 80))


def load_transcript(path, language='auto', project=None):
    """The saved transcript of this video file, or None (missing, of another file, or another language)."""
    try:
        with open(_transcript_base(path, project) + '.json', encoding='utf-8') as f:
            data = json.load(f)
        if data.get('source') != path or data.get('source_size') != os.path.getsize(path):
            return None
    except (IOError, OSError, ValueError, AttributeError):
        return None
    if language != 'auto' and data.get('language') != language:
        return None
    return data


def write_text(path, text):
    with io.open(path + '.part', 'w', encoding='utf-8') as f:
        f.write(text)
    os.replace(path + '.part', path)


def check_whisper():
    if not whisper.find_whisper():
        raise ToolError('transcribe needs whisper.cpp (whisper-cli): brew install whisper-cpp, or build it from '
                        'https://github.com/ggml-org/whisper.cpp; CUTTINGS_WHISPER_CLI can point to it.')
    if not whisper.find_model():
        raise ToolError('No whisper.cpp model found. Download one (for example ggml-small.bin from '
                        'https://huggingface.co/ggerganov/whisper.cpp) into ~/.cache/whisper-cpp, or set '
                        'CUTTINGS_WHISPER_MODEL to its path.')


def voice_model():
    """The voice activity model (downloaded once), or None when it cannot be had: whisper then reads the whole
    sound and its made-up words on music are caught afterwards (timed_words.made_up)."""
    try:
        return models.vad_model()
    except Exception:
        return None


def transcribe_file(path, language, job=None):
    """Speech to text with word times; saves transcripts/<video>.json, .srt and .txt; returns the data."""
    check_whisper()
    duration, _ = sandbox.probe_sound(path)
    project = job.project if job else None
    base = _transcript_base(path, project)
    work = tempfile.mkdtemp(dir=os.path.dirname(base), prefix='.work-')
    name = os.path.basename(path)
    try:
        wav = os.path.join(work, 'audio.wav')
        if job:
            job.progress = 'reading the sound of %s' % name
        result = sandbox.run_media('ffmpeg', ['-y', '-i', 'file:' + path, '-vn', '-ac', '1', '-ar', '16000',
                                      '-c:a', 'pcm_s16le', 'file:' + wav],
                           timeout=max(60, duration / 3), cpu_seconds=max(config.MEDIA_CPU_SECONDS, duration))
        if result.returncode != 0 or not os.path.isfile(wav) or os.path.getsize(wav) < 1000:
            raise ToolError('No sound could be read from %s (does the video have sound?).' % name)

        def progress(percent):
            if job:
                job.progress = 'transcribing %s: %d%%' % (name, percent)
        # wait in short steps: the status names what runs now, and changes the moment this one starts
        while not state.session.whisper_lock.acquire(timeout=1):
            if job:
                if job.cancel.is_set():
                    raise jobs.Cancelled('cancelled')
                job.progress = 'waiting for the transcription of %s to finish' % (state.session.whisper_holder or 'another video')
        try:
            state.session.whisper_holder = name
            if job:
                if job.cancel.is_set():
                    raise jobs.Cancelled('cancelled')
                job.progress = 'transcribing %s: starting (loading the speech model)' % name
            started = _time.time()
            vad = voice_model()
            words_file = whisper.run_whisper(wav, os.path.join(work, 'words'), language,
                                             job.cancel if job else None, progress, vad=vad)
        finally:
            state.session.whisper_holder = None
            state.session.whisper_lock.release()
        with io.open(words_file, encoding='utf-8', errors='replace') as f:
            raw = json.load(f)
        words = timed_words.words_from_whisper(raw)
        not_speech = timed_words.made_up(words)
        if not_speech:          # whisper wrote something on music or noise: that is not what was said
            words = []
        lines = timed_words.group_lines(words)
        whisper.MEASURED_SPEED[whisper.find_model()] = max(0.05, (_time.time() - started) / max(1.0, duration))
        data = {'source': path, 'source_size': os.path.getsize(path), 'duration': round(duration, 2),
                'language': ((raw.get('result') or {}).get('language') or language) if words else None,
                'model': os.path.basename(whisper.find_model()), 'seconds_taken': round(_time.time() - started),
                'words': [[round(s, 2), round(e, 2), w] for s, e, w in words], 'lines': lines,
                'voice_check': bool(vad and whisper.takes_vad(whisper.find_whisper())), 'not_speech': not_speech or None}
        write_text(base + '.srt', timed_words.to_srt(lines))
        write_text(base + '.txt', '\n'.join('[%s] %s' % (formatting.clock(l['start']), l['text']) for l in lines) + '\n')
        write_text(base + '.json', json.dumps(data, ensure_ascii=False, indent=1))
        return data
    finally:
        shutil.rmtree(work, ignore_errors=True)


def transcribe_job(job, path, language):
    try:
        data = transcribe_file(path, language, job)
    finally:
        state.session.transcribing.pop(path, None)
    if not data['lines']:
        return ['No speech found in %s (music, sounds or silence only): nothing to transcribe. transcribe(%r) says why.'
                % (os.path.basename(path), job.ids[0])]
    return ['Transcript of %s saved (%d lines): %s.txt - call transcribe(%r) to read it.'
            % (os.path.basename(path), len(data['lines']), _transcript_base(path, job.project), job.ids[0])]


def transcript_text(data, part=1):
    path = data['source']
    lines = ['[%s] %s' % (formatting.clock(l['start']), l['text']) for l in data['lines']]
    chunks, current = [], []
    for line in lines:
        if current and sum(len(x) + 1 for x in current) + len(line) > config.ARTICLE_PART_CHARS:
            chunks.append(current)
            current = []
        current.append(line)
    chunks.append(current)
    part = min(max(1, int(part or 1)), len(chunks))
    header = ['Transcript of %s (%s long, language %s, %d words, whisper %s)' % (
                  os.path.basename(path), formatting.clock(data.get('duration') or 0), data.get('language') or 'none',
                  len(data.get('words') or []), data.get('model')),
              'Files: %s.txt, .srt (subtitles), .json (times of each word)' % _transcript_base(path)]
    if len(chunks) > 1:
        header.append('Part %d of %d%s' % (part, len(chunks), ' - call again with part=%d for the next' % (part + 1)
                                           if part < len(chunks) else ''))
    if not lines:
        header.append('No speech found: %s. Nothing is said in it that a transcript could give (music, sounds or '
                      'silence only).' % (('whisper wrote something, but not speech - %s' % data['not_speech'])
                                          if data.get('not_speech') else
                                          'the voice check found no voice in it' if data.get('voice_check')
                                          else 'no words were recognised'))
    said = mentions.mention_times([tuple(w) for w in data.get('words') or []], privacy.listed_people())
    for name, moments in sorted(said.items()):
        header.append('Do-not-show: %s is named at %s (on the project\'s do-not-show list; avoid these moments)'
                      % (name, ', '.join(formatting.clock(t) for t in moments[:30])))
    header.append('Speech recognition can mishear names and numbers: check a moment with find_moment before quoting it.')
    return '\n'.join(header + [safety.UNTRUSTED_START % 'speech in the video'] + chunks[part - 1]
                     + [safety.UNTRUSTED_END % 'speech in the video'])
