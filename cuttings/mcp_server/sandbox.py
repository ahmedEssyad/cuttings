"""ffmpeg and ffprobe run with limits: local files only, known containers, CPU and memory caps."""

import os
import subprocess
try:
    import resource  # POSIX: CPU and memory limits for ffmpeg
except ImportError:  # Windows
    resource = None

from mcp.server.mcpserver.exceptions import ToolError

from cuttings.mcp_server import config


def media_limits(cpu_seconds=config.MEDIA_CPU_SECONDS):
    """A function run in the ffmpeg/ffprobe child process: caps its CPU time and memory."""
    def limit_process():
        for limit, value in ((resource.RLIMIT_CPU, int(cpu_seconds)), (resource.RLIMIT_AS, config.MEDIA_MEMORY)):
            try:
                resource.setrlimit(limit, (value, value))
            except (ValueError, OSError):
                pass  # e.g. macOS does not support RLIMIT_AS
    return limit_process


def run_media(tool, arguments, timeout=60, cpu_seconds=config.MEDIA_CPU_SECONDS):
    """ffmpeg/ffprobe on a local file only: -protocol_whitelist file keeps a disguised playlist from
    making it fetch other files or addresses, and the process gets CPU and memory limits (encoding a
    clip needs more CPU time: cpu_seconds)."""
    command = [tool, '-v', 'error', '-protocol_whitelist', 'file'] + arguments
    return subprocess.run(command, capture_output=True, text=True, timeout=timeout,
                          preexec_fn=(media_limits(cpu_seconds) if resource is not None else None))


def probe_video(path):
    """(duration in seconds, container) of a real video file, or a ToolError."""
    try:
        probe = run_media('ffprobe', ['-show_entries', 'format=duration,format_name', '-of',
                                      'default=noprint_wrappers=1', 'file:' + path], timeout=30)
    except (OSError, subprocess.SubprocessError):
        raise ToolError('Could not read %s: is it a video?' % path)
    fields = dict(line.split('=', 1) for line in probe.stdout.splitlines() if '=' in line)
    containers = set((fields.get('format_name') or '').split(','))
    if not containers & config.VIDEO_CONTAINERS:
        raise ToolError('%s is not a video file this tool reads (found: %s).' % (
            os.path.basename(path), fields.get('format_name') or 'nothing'))
    try:
        return float(fields.get('duration')), fields.get('format_name')
    except (TypeError, ValueError):
        raise ToolError('Could not read the length of %s.' % path)


def probe_sound(path):
    """(length in seconds of the sound, container) of a video or of a sound file (mp3, m4a, wav, ogg, flac...),
    or a ToolError. The length is the sound's own: a file can hold a picture track longer than its sound (a
    21 s sound under a looped picture was read as 1:24)."""
    try:
        probe = run_media('ffprobe', ['-select_streams', 'a:0', '-show_entries',
                                      'stream=duration:format=duration,format_name', '-of', 'default=noprint_wrappers=1',
                                      'file:' + path], timeout=30)
    except (OSError, subprocess.SubprocessError):
        raise ToolError('Could not read %s: is it a video or a sound file?' % path)
    fields = [line.split('=', 1) for line in probe.stdout.splitlines() if '=' in line]
    name = next((value for key, value in fields if key == 'format_name'), '')
    if not set(name.split(',')) & (config.VIDEO_CONTAINERS | config.SOUND_CONTAINERS):
        raise ToolError('%s is not a video or sound file this tool reads (found: %s).' % (os.path.basename(path), name or 'nothing'))
    lengths = [value for key, value in fields if key == 'duration']     # the sound's first, then the file's
    if len(lengths) < 2:
        raise ToolError('%s has no sound.' % os.path.basename(path))
    for value in lengths:
        try:
            return float(value), name
        except ValueError:
            continue
    raise ToolError('Could not read the length of %s.' % path)
