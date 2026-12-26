"""harvest_moments."""

import os
import re
import shutil
import tempfile

from mcp.server.mcpserver import Image
from mcp.server.mcpserver.exceptions import ToolError

from cuttings.mcp_server import (
    app, clip_analysis, config, formatting, jobs, profiles, project_videos, sandbox, state, transcripts)
from cuttings.mcp_server.tools import clip, manifest
from cuttings.media import broadcast, detection, footage_quality, models, timed_words
from cuttings.research import ocr, story_moments


def _harvest_work(job, path, limit, short=0, cut=False, video=None):
    duration, _ = sandbox.probe_video(path)
    overlays, quality, faces = [], None, None
    moments = []
    if job is not None:
        job.progress = 'listening for loud moments'
    try:
        loud = sandbox.run_media('ffmpeg', ['-v', 'info', '-nostats', '-i', 'file:' + path, '-vn', '-af', 'ebur128', '-f', 'null', '-'],
                         timeout=max(120, duration), cpu_seconds=max(config.MEDIA_CPU_SECONDS, duration))
        for start, end, peak in story_moments.loud_moments(story_moments.parse_ebur128(loud.stderr)):
            moments.append((start, end, 'loud', 'sound %.0f LU above the rest: applause, a crowd, shouting?' % (peak - 0)))
    except Exception:
        pass
    if job is not None:
        job.progress = 'finding cuts'
    try:
        scenes = sandbox.run_media('ffmpeg', ['-v', 'info', '-nostats', '-i', 'file:' + path, '-an', '-vf',
                                      "select='gt(scene,0.35)',showinfo", '-f', 'null', '-'],
                           timeout=max(120, duration * 2), cpu_seconds=max(config.MEDIA_CPU_SECONDS, duration * 2))
        cuts = story_moments.parse_scenes(scenes.stderr)
    except Exception:
        cuts = []
    data = transcripts.load_transcript(path)
    entities = profiles.project_entities()
    if data and data.get('lines'):
        for start, end, text in story_moments.quotable([tuple(l) for l in data['lines']], entities):
            moments.append((start, end, 'quote', '"%s"' % text))
    step = max(2.0, duration / 40.0)
    times = [round(i * step + step / 2, 2) for i in range(int(duration // step))][:40]
    work = tempfile.mkdtemp(dir=state.session.project_dir('.cache'))
    try:
        if job is not None:
            job.progress = 'looking at %d frames' % len(times)
        project_videos.grab_frames(path, times, work)
        frames = sorted(os.path.join(work, n) for n in os.listdir(work) if n.lower().endswith('.jpg'))
        stamps = dict(zip(frames, times))
        try:
            # a face, not a pair of hands: confident detections, seen in two frames in a row or one large and
            # very confident one
            faces = detection.detect_faces(frames, models.face_model(), min_score=0.85)
            with_faces = [(stamps[f], found) for f, found in zip(frames, faces) if found and f in stamps]
            for start, end in story_moments.spans_of([t for t, _ in with_faces], step * 1.5):
                inside = [found for t, found in with_faces if start <= t <= end]
                strongest = max((face for f in inside for face in f), key=lambda face: face[4])
                if len(inside) < 2 and not (strongest[4] >= 0.93 and strongest[2] >= 0.06):
                    continue
                most = max(len(f) for f in inside)
                close = max(max(face[2] for face in f) for f in inside) > 0.12
                moments.append((max(0, start - step / 2), min(duration, end + step / 2), 'people',
                                '%s on screen%s' % ('%d faces' % most if most > 1 else 'a face',
                                                    ', close-up' if close else '')))
        except Exception:
            pass
        try:
            read = ocr.read_text(frames)
            overlays = broadcast.broadcast_overlays([(stamps[f], read.get(f) or []) for f in frames if f in stamps], step)
            overlay_texts = set(timed_words.fold(o['text']) for o in overlays)
            texts = [(stamps[f], ocr.picture_words([l for l in read.get(f) or []
                                                          if timed_words.fold(l.get('text')) not in overlay_texts]))
                     for f in frames if f in stamps and read.get(f)]
            texts = [(t, re.sub(r'\s+', ' ', w).strip()) for t, w in texts if len(w.split()) >= 2]
            for start, end in story_moments.spans_of([t for t, _ in texts], step * 1.5):
                words = next(w for t, w in texts if start <= t <= end)
                moments.append((max(0, start - step / 2), min(duration, end + step / 2), 'text', 'on screen: "%s"' % words[:80]))
        except Exception:
            pass
        if job is not None:
            job.progress = 'judging the quality'
        quality = clip_analysis.source_quality(path, 0, duration, [(stamps[f], f) for f in frames if f in stamps], faces, overlays)
    finally:
        shutil.rmtree(work, ignore_errors=True)
    temporary = [span for o in overlays if o['kind'] in broadcast.TEMPORARY_KINDS for span in o['spans']]

    def overlay_in(start, end):
        return sorted(set(o['text'] for o in overlays if o['kind'] in broadcast.TEMPORARY_KINDS
                          for a, b in o['spans'] if a < end and start < b))
    order = {'quote': 0, 'loud': 1, 'people': 2, 'text': 3}
    moments = sorted(moments, key=lambda m: (order[m[2]], m[0]))[:limit]
    moments.sort(key=lambda m: m[0])
    lines = ['%d moments in %s (%s long)%s:' % (len(moments), os.path.basename(path), formatting.clock(duration),
                                                '' if data else ' - transcribe it to find quotes too')]
    for start, end, kind, text in moments:
        over = overlay_in(start, end)
        lines.append('  %s-%s  %-6s %s%s' % (formatting.clock(start), formatting.clock(end), kind, text[:150],
                                             ' [overlay: %s]' % ', '.join(over[:3]) if over else ''))
    if cuts:
        lines.append('Cuts at: %s' % ', '.join(formatting.clock(t) for t in cuts[:30]) + (' ...' if len(cuts) > 30 else ''))
    if overlays:
        lines.append('Broadcast overlays: ' + '; '.join(broadcast.overlay_line(o, clock=formatting.clock) for o in overlays[:8]))
    if quality:
        lines.append('Source quality: ' + footage_quality.quality_text(quality))
    pieces = footage_quality.short_pieces(duration, cuts, temporary, count=short) if short else []
    if pieces:
        lines.append('%d short pieces (1-2 s, inside one shot, no temporary overlay) for a fast edit:' % len(pieces))
        lines.append('  ' + ', '.join('%s-%s' % (formatting.clock_tenths(a), formatting.clock_tenths(b)) for a, b in pieces))
    saved = []
    if pieces and cut:
        for number, (a, b) in enumerate(pieces, 1):
            if job is not None:
                if job.cancel.is_set():
                    break
                job.progress = 'cutting short piece %d of %d' % (number, len(pieces))
            try:
                # each piece is looked at closely (a frame a second): the video's own samples are seconds apart
                clip.cut_clip(path, '%.2f' % a, '%.2f' % b)
            except ToolError as e:
                lines.append('  %s-%s not cut: %s' % (formatting.clock_tenths(a), formatting.clock_tenths(b), e))
                continue
            real = os.path.realpath(path)
            entry = next((e for e in reversed(state.session.manifest()) if e.get('type') == 'clip' and e.get('source_file')
                          and os.path.realpath(e['source_file']) == real and (e.get('start'), e.get('end')) ==
                          (round(a, 2), round(b, 2))), None)
            over = [o for o in (entry or {}).get('overlays') or []
                    if o.get('in_clip') and o['kind'] in broadcast.TEMPORARY_KINDS]
            if entry and over:
                manifest.forget([entry['file']], delete=True)
                lines.append('  %s-%s dropped: it shows %s' % (formatting.clock_tenths(a), formatting.clock_tenths(b), ', '.join(
                    '"%s" (%s)' % (o['text'], broadcast.OVERLAY_KINDS[o['kind']]) for o in over[:3])))
                continue
            saved.append((round(a, 2), round(b, 2)))
        if saved:
            real = os.path.realpath(path)

            def mark(entries):
                for e in entries:
                    if e.get('type') == 'clip' and e.get('source_file') and os.path.realpath(e['source_file']) == real \
                            and (e.get('start'), e.get('end')) in saved:
                        e['harvested'] = 'short piece'
                return entries
            state.session.change_manifest(mark)
            lines.append('Cut %d short pieces into clips/ (original framing; each checked for overlays, its source '
                         'quality recorded).' % len(saved))
    elif pieces:
        lines.append('harvest_moments(%r, short=%d, cut=True) saves them as clips.' % (video or os.path.basename(path), len(pieces)))
    lines.append('cut_clip(%r, start, end) saves one; video_frames shows any range.' % os.path.basename(path))
    if quality or cuts:
        real = os.path.realpath(path)

        def remember(entries):
            for e in entries:
                if e.get('file') and os.path.realpath(e['file']) == real:
                    e['cuts'] = [round(c, 2) for c in cuts]      # the shot changes, for whoever frames the video
                    if quality:
                        e['source_quality'] = quality
                        e['overlays'] = [{'kind': o['kind'], 'text': o['text'], 'can_cut': True,
                                          'box': [round(float(v), 4) for v in o['box']],
                                          'spans': [[a, b] for a, b in o['spans']]} for o in overlays] or None
            return entries
        state.session.change_manifest(remember)
    return lines, moments


@app.server.tool(structured_output=False)
def harvest_moments(video: str, limit: int = 15, short: int | None = None, cut: bool = False) -> list:
    """The usable moments of a downloaded video, with times: quotes (complete sentences with a number or a
    listed name, from its transcript), loud moments (applause, a crowd, shouting: the sound rises well
    above the rest), people on screen (faces found, close-ups noted - no recognition), text on screen
    (headlines, slides), and the cuts. Also: the broadcast overlays it carries ("UP NEXT", "LIVE", tickers,
    channel logos) with their times - moments under one are marked - and its quality (real detail, webcam or
    video call look), recorded on the video. short: how many 1-2 second pieces to list for a fast edit
    (default 12 for a video of a minute or more, else 4; at most 40): the middle of each shot, never across
    a cut or a temporary overlay; cut=True saves them as clips (original framing). A frame of each moment
    is shown. Long videos run as a background job."""
    path = project_videos.video_path(video, 'harvest_moments')
    duration, _ = sandbox.probe_video(path)
    limit = min(max(1, limit), 30)
    short = min(max(0, int(short)), 40) if short is not None else (12 if duration >= 60 else 4)
    if duration > 600:
        job = jobs.start_job([os.path.basename(path)], lambda job, p, l, n, c, v: _harvest_work(job, p, l, n, c, v)[0],
                         path, limit, short, cut, video, what='harvest_moments(%r, short=%d, cut=%s)' % (video, short, cut))
        return ['%s is %s long: looking for moments in the background as %s (job_status).' % (
            os.path.basename(path), formatting.clock(duration), job.id)]
    lines, moments = _harvest_work(None, path, limit, short, cut, video)
    folder = tempfile.mkdtemp(dir=state.session.project_dir('.cache'))
    try:
        tiles = project_videos.grab_frames(path, [min(duration - 0.1, (s + e) / 2) for s, e, _, _ in moments[:12]], folder)
    except Exception:
        tiles = []
    finally:
        shutil.rmtree(folder, ignore_errors=True)
    return ['\n'.join(lines)] + ([Image(data=project_videos.frames_sheet(tiles), format='jpeg')] if tiles else [])
