"""Videos in a project: finding them, frames, streams, the encoder."""

import json
import os
import re
import shutil
import subprocess

from mcp.server.mcpserver.exceptions import ToolError

from cuttings.mcp_server import (
    asset_checks, config, formatting, imaging, safety, sandbox, state)
from cuttings.mcp_server.tools import clip


def video_path(video, tool='this tool'):
    """The file of a downloaded video: an id (vid-...) after download, or a file in the projects folder."""
    if not shutil.which('ffmpeg') or not shutil.which('ffprobe'):
        raise ToolError('%s needs ffmpeg (https://ffmpeg.org/download.html).' % tool)
    # an id or name from the manifest (img-cq36, "clip 10", a file name), as check_assets and coverage take
    entries = [e for e in state.session.manifest() if e.get('file') and os.path.isfile(e['file'])]
    found = asset_checks.find_entry(entries, video)
    if found is not None:
        return safety.project_file(found['file'])
    try:
        record = state.session.result(video)
    except ToolError:
        raise ToolError('No video %r in this run or in the manifest of project %s.' % (video, state.session.project))
    if record is not None:
        if not record.get('file'):
            raise ToolError('%s has not been downloaded yet: download([%r]) first.' % (video, video))
        return safety.project_file(record['file'])
    return safety.project_file(video)


def grab_frames(path, times, folder, precise=False):
    """[(label, PIL image)] of the frames at times (seconds), saved as JPEGs in folder."""
    tiles = []
    for moment in times:
        label = formatting.clock_tenths(moment) if precise else formatting.clock(moment)
        out = os.path.join(folder, '%s.jpg' % label.replace(':', '-'))
        try:
            result = sandbox.run_media('ffmpeg', ['-y', '-ss', '%.3f' % moment, '-i', 'file:' + path, '-frames:v', '1',
                                          '-vf', 'scale=640:-2', 'file:' + out])
        except (OSError, subprocess.SubprocessError):
            continue
        if result.returncode == 0 and os.path.isfile(out):
            with imaging.open_image(out) as frame:
                tiles.append((label, frame.copy()))
    return tiles


def frames_sheet(tiles):
    # vertical videos (shorts, reels) get tall tiles, so the frames are not shrunk into narrow strips
    vertical = tiles[0][1].height > tiles[0][1].width
    columns, width, height = config.TALL_SHEET if vertical else (config.SHEET_COLUMNS, config.TILE_WIDTH, config.TILE_HEIGHT)
    return imaging.contact_sheet(tiles, min(columns, len(tiles)), width, height)


def video_streams(path):
    """(width, height as shown - phone videos may be rotated -, has sound, frame rate such as '30000/1001')."""
    try:
        probe = sandbox.run_media('ffprobe', ['-show_entries', 'stream=codec_type,width,height,avg_frame_rate:'
                                      'stream_side_data=rotation:stream_tags=rotate', '-of', 'json', 'file:' + path],
                          timeout=30)
        streams = json.loads(probe.stdout or '{}').get('streams') or []
    except (OSError, subprocess.SubprocessError, ValueError):
        raise ToolError('Could not read %s.' % os.path.basename(path))
    video = next((s for s in streams if s.get('codec_type') == 'video' and s.get('width')), None)
    if video is None:
        raise ToolError('%s has no picture.' % os.path.basename(path))
    rotation = (video.get('tags') or {}).get('rotate') or next(
        (d.get('rotation') for d in video.get('side_data_list') or [] if 'rotation' in d), 0)
    width, height = int(video['width']), int(video['height'])
    try:
        if abs(int(float(rotation))) % 180 == 90:
            width, height = height, width
    except (TypeError, ValueError):
        pass
    rate = str(video.get('avg_frame_rate') or '')
    try:
        number, _, divisor = rate.partition('/')
        if not (1 <= float(number) / float(divisor or 1) <= 120):
            raise ValueError(rate)
    except (ValueError, ZeroDivisionError):
        rate = '25'
    return width, height, any(s.get('codec_type') == 'audio' for s in streams), rate


_ENCODER = []


def video_encoder():
    """H.264 settings for clips: libx264 if ffmpeg has it (best quality per size), else what there is."""
    if not _ENCODER:
        try:
            encoders = subprocess.run(['ffmpeg', '-hide_banner', '-encoders'], capture_output=True, text=True,
                                      timeout=20).stdout
        except (OSError, subprocess.SubprocessError):
            encoders = ''
        if re.search(r'\slibx264\s', encoders):
            _ENCODER.append(['-c:v', 'libx264', '-preset', 'veryfast', '-crf', '18', '-pix_fmt', 'yuv420p'])
        elif re.search(r'\sh264_videotoolbox\s', encoders):
            _ENCODER.append(['-c:v', 'h264_videotoolbox', '-b:v', '10M', '-pix_fmt', 'yuv420p'])
        else:
            _ENCODER.append(['-c:v', 'mpeg4', '-q:v', '2'])
    return _ENCODER[0]


def sample_frames(path, start, end, work, width=640, count=clip.FACE_SAMPLES):
    """JPEGs of count frames evenly spread between start and end, written into work."""
    frames = []
    for number in range(count):
        moment = start + (end - start) * (number + 0.5) / count
        out = os.path.join(work, '%02d.jpg' % number)
        result = sandbox.run_media('ffmpeg', ['-y', '-ss', '%.3f' % moment, '-i', 'file:' + path, '-frames:v', '1',
                                      '-vf', 'scale=%d:-2' % width, 'file:' + out])
        if result.returncode == 0 and os.path.isfile(out):
            frames.append(out)
    return frames
