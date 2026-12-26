"""cut_clip: an exact clip, reframed for the format, away from faces cut and text."""

import os
import re
import shutil
import subprocess
import tempfile

from mcp.server.mcpserver import Image
from mcp.server.mcpserver.exceptions import ToolError

from cuttings.mcp_server import (
    app, clip_analysis, clip_tracks, failures, formatting, privacy, profiles, project_videos, sandbox, state, transcripts)
from cuttings.mcp_server.saving import video_files
from cuttings.mcp_server.tools import download
from cuttings.media import (
    broadcast, detection, footage_quality, framing, mentions, sizes, timed_words)


MAX_CLIP_SECONDS = 600
FACE_SAMPLES = 12
CROPS = ('center', 'auto-face', 'auto-content', 'left', 'right', 'top', 'bottom')


@app.server.tool(structured_output=False)
def cut_clip(video: str, start: str, end: str, aspect: str = 'original', crop: str = 'center',
             mute: bool = False, blur_faces: bool = False, subject: str = 'largest', target: str | None = None,
             avoid_text: bool | str | None = None, overlays: bool = True, track: bool = True) -> list:
    """Save part of a downloaded video (vid-... or a file in the projects folder) as an MP4 in clips/,
    cut exactly at start and end (seconds such as 83.5, or m:ss such as 1:23.5; at most 10 minutes).
    aspect: 'original' (default), '9:16' (TikTok, Reels, Shorts), '1:1', '4:5', '16:10', or any W:H.
    crop, when the aspect changes: 'center' (default), 'auto-face' (follows a face: faces are located in
    frames of the clip and grouped into people; nobody is identified), 'auto-content' (for a video laid out
    in a news template - a title card or a frame around an inner video: crops to the moving picture first,
    then follows a face inside it), 'left', 'right', 'top' or 'bottom'. subject, for auto-face/auto-content:
    'largest' (default: the person with the most face over the clip), 'steady' (on screen the longest), or
    a position 'x,y' (fractions, e.g. '0.7,0.35'). The reply warns when the face does not fit the crop.
    target: the edit's size, e.g. '1920x1200' (default: the usual size for the aspect); the reply warns
    when the clip is smaller and will look soft. avoid_text: keep burned-in captions out of the crop -
    subtitles, name labels and tickers in the lower part of the picture (on by default when the aspect changes
    or with auto-face; True also for 'original': the same shape, framed away from them; False: off). Text in
    the scene (a backdrop such as "European Parliament", signs, slides) is not a caption and is kept;
    avoid_text='all' crops for every text found. The crop is placed, and if needed made a little smaller,
    to leave the text out; the reply says what was left out and what is still in.
    overlays (default True): look for what a broadcast lays over the picture in this part of the source -
    cues such as "UP NEXT", "LIVE", "BREAKING", tickers and graphics strips, channel logos, captions - and
    report each with its times; with avoid_text on they are kept out of the crop too, and the reply gives the
    longest range without the temporary ones to cut instead. The clip's record keeps its source quality: the
    real size and detail (a blown-up video looks soft), whether it looks like a webcam or a video call, and
    the overlays burned into it.
    track (default True): the clip's record also gets what an editor needs to frame it in ANY shape: 'track'
    (every 0.5 s the face boxes, each followed as a person p1, p2... inside a shot, and the subject box; the
    speaker when one face is alone on screen while words are said - nobody is identified), 'cuts' (the shot
    changes inside the clip) and 'inner_picture' (the real picture when bars were added around it). Boxes are
    shares of the clip's frame from the top left. For a cut rendered in several shapes, keep aspect='original':
    a crop made here is for good. Each overlay has 'clip_box' and 'can_cut' (it may be cropped away first).
    mute: drop the sound. blur_faces: blur every face in every frame (faces are located, nobody is
    identified) - for footage where a private person may appear; check the returned frames, a face seen
    from the side or very small can be missed. Returns frames of the clip to check the framing; the clip
    is recorded in the manifest with the credits of its source video."""
    path = project_videos.video_path(video, 'cut_clip')
    try:
        start_s, end_s = timed_words.parse_time(start), timed_words.parse_time(end)
        ratio = framing.parse_aspect(aspect)
    except ValueError as e:
        raise ToolError(str(e))
    crop = (crop or 'center').strip().lower()
    if crop not in CROPS:
        raise ToolError('crop must be one of %s.' % ', '.join(CROPS))
    try:
        subject = framing.parse_subject(subject)
        sizes.size_warning(1, 1, None, target)  # checks the target's form
    except ValueError as e:
        raise ToolError(str(e))
    settings = profiles.read_profile()
    if target and not settings.get('edit_size'):
        # the edit's size, remembered: download then fetches videos large enough for it
        settings['edit_size'] = '%dx%d' % sizes.parse_size(target)
        profiles.save_profile(settings)
    elif not target and settings.get('edit_size') and download.same_shape(aspect, settings['edit_size']):
        target = settings['edit_size']
    duration, _ = sandbox.probe_video(path)
    end_s = min(end_s, duration)
    if start_s < 0 or end_s - start_s < 0.2:
        raise ToolError('Choose start before end, inside the video (%s long).' % formatting.clock(duration))
    length = end_s - start_s
    if length > MAX_CLIP_SECONDS:
        raise ToolError('Clips are at most %d minutes; this one would be %s.' % (MAX_CLIP_SECONDS // 60, formatting.clock(length)))
    width, height, has_sound, rate = project_videos.video_streams(path)
    plan, filters, region = None, [], None
    if crop == 'auto-content':
        region = clip_analysis.content_region(path, start_s, end_s, width, height)
    every_text = isinstance(avoid_text, str) and avoid_text.strip().lower() == 'all'
    if isinstance(avoid_text, str) and not every_text:
        if avoid_text.strip().lower() not in ('true', 'captions', 'false', ''):
            raise ToolError("avoid_text is True, False or 'all'.")
        avoid_text = avoid_text.strip().lower() in ('true', 'captions')
    if avoid_text is None:
        # on when the framing changes; for auto-content at the original shape the template (where the
        # captions usually are) is already cut away, and text inside the picture is part of it
        avoid_text = bool(ratio) or crop == 'auto-face'
    scene_text = 0
    # the overlay scan runs alongside the face/text analysis and the encoding; the crop waits for it only
    # when it has to keep overlays out
    scanning = clip_analysis.SCAN_POOL.submit(clip_analysis.scan_part, path, start_s, end_s) if overlays else None
    scan, found_overlays = None, []

    def scanned():
        try:
            return scanning.result(timeout=300) if scanning else None
        except Exception:
            return None
    if ratio or region or avoid_text:
        want_faces = crop == 'auto-face' or (crop == 'auto-content' and ratio and not isinstance(subject, tuple))
        faces = text = None
        if want_faces or avoid_text:
            try:
                faces, text = clip_analysis.analyse(path, start_s, end_s, faces=want_faces, text=avoid_text)
            except ToolError:
                if crop == 'auto-face' or avoid_text:
                    raise
        if text is not None and not every_text:
            # only captions, name bars and tickers: a backdrop's words are part of the scene
            text, scene_text = detection.overlay_text(
                text, (region[0] / float(width), region[1] / float(height), region[2] / float(width),
                       region[3] / float(height)) if region else None)
        if avoid_text and scanning:
            scan = scanned()
            found_overlays = (scan or {}).get('overlays') or []
        if avoid_text and found_overlays:
            # a broadcast's cues, strips and logos are kept out like captions (wherever they are)
            boxes = [o['box'] for o in found_overlays if o['kind'] != 'caption']
            text = [list(frame) + boxes for frame in (text or [[] for _ in range(FACE_SAMPLES)])]
        plan = framing.plan_crop(width, height, ratio, crop, faces, subject, region, text if avoid_text else None)
        if (plan['w'], plan['h']) != (width, height):
            filters.append('crop=%d:%d:%d:%d' % (plan['w'], plan['h'], plan['x'], plan['y']))
    if crop == 'auto-content' and not region:
        plan = plan or {'w': width, 'h': height, 'note': ''}
        plan['note'] = '; '.join(n for n in ('no template found: the whole picture is used', plan['note']) if n)
    folder = state.session.project_dir('clips')
    number = state.session.next_number(folder)
    stem = re.sub(r'^\d+\.', '', formatting.stem(path, 50)) or 'clip'   # the source's own number is not repeated
    name = '%d.%s %s-%s%s.mp4' % (number, stem, formatting.file_clock(start_s), formatting.file_clock(end_s),
                                 ' ' + aspect.replace(':', 'x') if ratio else '')
    out = os.path.join(folder, name)
    arguments = (['-y', '-ss', '%.3f' % start_s, '-i', 'file:' + path, '-t', '%.3f' % length]
                 + (['-vf', ','.join(filters)] if filters else []) + project_videos.video_encoder()
                 + (['-an'] if mute or not has_sound else ['-c:a', 'aac', '-b:a', '192k'])
                 + ['-movflags', '+faststart', '-f', 'mp4', 'file:' + out + '.part'])
    blurred = None
    try:
        if blur_faces:
            if not filters:  # H.264 needs even sizes
                filters.append('scale=trunc(iw/2)*2:trunc(ih/2)*2')
                width, height = width // 2 * 2, height // 2 * 2
            size = (plan['w'], plan['h']) if plan else (width, height)
            blurred = clip_analysis.encode_blurred(path, start_s, length, filters, size[0], size[1], rate,
                                      has_sound and not mute, out + '.part')
            failed, error = not os.path.isfile(out + '.part'), []
        else:
            result = sandbox.run_media('ffmpeg', arguments, timeout=120 + length * 10, cpu_seconds=300 + length * 60)
            failed = result.returncode != 0 or not os.path.isfile(out + '.part')
            error = (result.stderr or '').strip().splitlines()[-1:] if failed else []
    except ToolError:
        state.session.images.remove_file(out + '.part')
        state.session.release_number(folder, number)
        raise
    except (OSError, subprocess.SubprocessError) as e:
        failed, error = True, [failures.plain_error(e)]
    if failed:
        state.session.images.remove_file(out + '.part')
        state.session.release_number(folder, number)
        raise ToolError('Could not cut the clip: %s' % (' '.join(error)[:300] or 'ffmpeg failed'))
    os.replace(out + '.part', out)
    shown_width, shown_height = (plan['w'], plan['h']) if plan else (width, height)
    work = tempfile.mkdtemp(prefix='cuttings-clip-')
    try:
        tiles = project_videos.grab_frames(out, [length * f for f in (0.1, 0.5, 0.9)], work, precise=True)
    finally:
        shutil.rmtree(work, ignore_errors=True)
    source = next((e for e in state.session.manifest() if e.get('file') and os.path.realpath(e['file']) == path), {})
    # names on the do-not-show list said during the clip (when the video has a transcript)
    transcript = transcripts.load_transcript(path)
    said = mentions.mention_times([tuple(w) for w in (transcript or {}).get('words') or []
                                      if start_s <= w[0] <= end_s], privacy.listed_people())
    measured = {}
    if track:
        try:      # where faces and the subject are, the shot changes, bars around the picture: for any shape
            measured = clip_tracks.measure(out, length, [w[0] - start_s for w in (transcript or {}).get('words') or []
                                                         if start_s <= w[0] <= end_s])
        except Exception as e:
            measured = {'note': 'the track could not be measured (%s)' % failures.plain_error(e)}
    entry = {'type': 'clip', 'file': out, 'source_file': path, 'start': round(start_s, 2), 'end': round(end_s, 2),
             'aspect': aspect if ratio else 'original', 'crop': crop if ratio else None, 'muted': bool(mute or not has_sound),
             'faces_blurred': bool(blur_faces), 'do_not_show': sorted(said) or None,
             'track': measured.get('track'), 'cuts': measured.get('cuts') if measured.get('track') else None,
             'inner_picture': measured.get('inner_picture')}
    for key in ('source_url', 'site', 'channel', 'channel_url', 'title', 'published', 'platform', 'license_hint', 'page'):
        if source.get(key):
            entry[key] = source[key]
    overlay_notes = []
    if scanning and scan is None:
        scan = scanned()
        found_overlays = (scan or {}).get('overlays') or []
    if scan is not None:
        crop_box = ((plan['x'] / float(width), plan['y'] / float(height), plan['w'] / float(width),
                     plan['h'] / float(height)) if plan and 'x' in plan else (0.0, 0.0, 1.0, 1.0))
        kept = []
        for o in found_overlays:
            x, y, w, h = o['box']
            cx0, cy0, cw, ch = crop_box
            inside = max(0.0, min(x + w, cx0 + cw) - max(x, cx0)) * max(0.0, min(y + h, cy0 + ch) - max(y, cy0))
            o = dict(o, in_clip=bool(inside > 0.3 * w * h), clip_box=clip_tracks.in_clip(o['box'], crop_box))
            kept.append(o)
        quality = dict(scan['quality'], clip_width=shown_width, clip_height=shown_height,
                       overlays=sorted(set('%s "%s"' % (o['kind'], o['text']) for o in kept if o['in_clip']))[:8])
        entry['overlays'] = [{'kind': o['kind'], 'text': o['text'], 'box': [round(float(v), 4) for v in o['box']], 'in_clip': o['in_clip'],
                              'clip_box': o['clip_box'], 'can_cut': True, 'spans': [[a, b] for a, b in o['spans']]} for o in kept] or None
        entry['source_quality'] = quality
        inside_clip = [o for o in kept if o['in_clip']]
        if inside_clip:
            overlay_notes.append('Overlays in the clip (times in the source): ' + '; '.join(
                broadcast.overlay_line(o, clock=formatting.clock_tenths) for o in inside_clip[:6]))
            temporary = [o for o in inside_clip if o['kind'] in broadcast.TEMPORARY_KINDS]
            if temporary:
                clean = broadcast.clean_ranges(inside_clip, start_s, end_s)
                overlay_notes.append(
                    'A clean range without them: %s-%s (%.1f s): cut_clip(%r, %r, %r) cuts it' % (
                        formatting.clock_tenths(clean[0][0]), formatting.clock_tenths(clean[0][1]), clean[0][1] - clean[0][0],
                        video, '%.1f' % clean[0][0], '%.1f' % clean[0][1]) if clean else
                    'No part of this range is free of them: choose another moment, or crop them out (avoid_text=\'all\')')
        out_of_crop = [o for o in kept if not o['in_clip']]
        if out_of_crop:
            overlay_notes.append('Kept out by the crop: ' + '; '.join(
                '"%s" (%s)' % (o['text'], broadcast.OVERLAY_KINDS[o['kind']]) for o in out_of_crop[:6]))
        if not kept:
            overlay_notes.append('No broadcast overlays seen in this part (cues, tickers, logos, captions)')
        if scan.get('note'):
            overlay_notes.append('Note: ' + scan['note'])
        overlay_notes.append('Source quality: ' + footage_quality.quality_text(quality))
    entry = dict((k, v) for k, v in entry.items() if v is not None or k in ('crop', 'do_not_show'))
    state.session.add_to_manifest(entry)
    text = ['Saved %s (%.1f s, %dx%d%s%s)' % (out, length, shown_width, shown_height,
                                             ', ' + aspect if ratio else '', ', no sound' if entry['muted'] else ''),
            'Cut from %s at %s - %s' % (os.path.basename(path), formatting.clock_tenths(start_s), formatting.clock_tenths(end_s))]
    if plan and plan['note']:
        text.append('Framing: ' + plan['note'])
    if scene_text:
        text.append("Text in the scene (a backdrop, signs: %d lines in the sampled frames) was not avoided - it is not "
                    "a caption; avoid_text='all' crops for it too" % scene_text)
    small = sizes.size_warning(shown_width, shown_height, ratio, target,
                                     have=min(width, height), best=video_files.best_offered(source))
    if small and source.get('replaced_by') and os.path.isfile(source['replaced_by']):
        small += '; a larger version is already in the project: %s - cut from it' % source['replaced_by']
    if small:
        text.append('WARNING: ' + small)
    if blurred:
        text.append('Faces blurred: a face was found in %d of %d frames (each stays blurred a little longer). '
                    'Check the frames below: a face seen from the side or very small can be missed.' % (blurred[1], blurred[0]))
    text += overlay_notes + (clip_tracks.lines(measured, bool(ratio)) if track else [])
    for name, moments in sorted(said.items()):
        text.append('Do-not-show: %s is named in this clip at %s of the video' % (name, ', '.join(formatting.clock(t) for t in moments)))
    if tiles:
        text.append('Frames of the clip at %s' % ', '.join(label for label, _ in tiles))
        return ['\n'.join(text), Image(data=project_videos.frames_sheet(tiles), format='jpeg')]
    return ['\n'.join(text)]
