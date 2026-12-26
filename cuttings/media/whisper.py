"""whisper.cpp: finding it and its model, how fast it runs here, running it."""

import glob
import os
import platform
import re
import shutil
import subprocess
import sys
import threading


# ------------------------------------------------------------------ whisper.cpp
WHISPER_COMMANDS = ('whisper-cli', 'whisper-cpp')
MODEL_DIRS = ('~/.cache/whisper-cpp', '~/.cache/whisper', '~/.cache/cuttings/whisper',
              '~/.local/src/whisper.cpp/models', '~/whisper.cpp/models',
              '/opt/homebrew/share/whisper-cpp', '/usr/local/share/whisper-cpp')
# Preferred models, best first. Apple Silicon runs large-v3-turbo on its GPU quickly; elsewhere it runs on
# the CPU, where small is the useful balance (measured on a 4-core Intel i7: small about 1x real time,
# large-v3-turbo about 2x).
MODELS_GPU = ('large-v3-turbo', 'large-v3', 'medium', 'small', 'base')
MODELS_CPU = ('small', 'base', 'medium', 'large-v3-turbo', 'large-v3')


def apple_silicon():
    return sys.platform == 'darwin' and platform.machine() == 'arm64'


def use_gpu():
    """whisper.cpp's Metal backend on Intel Macs returns empty transcripts (measured: 0 words with the GPU,
    87 without, same audio), so the GPU is used on Apple Silicon only, or when CUTTINGS_WHISPER_GPU=1."""
    setting = os.environ.get('CUTTINGS_WHISPER_GPU')
    if setting in ('0', '1'):
        return setting == '1'
    return apple_silicon()


def find_whisper():
    configured = os.environ.get('CUTTINGS_WHISPER_CLI')
    if configured:
        return shutil.which(configured) or (configured if os.path.isfile(configured) else None)
    for name in WHISPER_COMMANDS:
        found = shutil.which(name) or (os.path.expanduser('~/.local/bin/' + name)
                                       if os.path.isfile(os.path.expanduser('~/.local/bin/' + name)) else None)
        if found:
            return found
    return None


def find_model():
    """Path of a ggml whisper model: CUTTINGS_WHISPER_MODEL (a path, or a name such as small) or the best one
    found in the usual folders."""
    setting = os.environ.get('CUTTINGS_WHISPER_MODEL', '').strip()
    if setting and os.path.isfile(os.path.expanduser(setting)):
        return os.path.expanduser(setting)
    found = {}
    for folder in MODEL_DIRS:
        for path in glob.glob(os.path.join(os.path.expanduser(folder), 'ggml-*.bin')):
            name = os.path.basename(path)[5:-4]
            found.setdefault(name, path)
    if setting:
        return found.get(setting) or next((p for n, p in sorted(found.items()) if n.startswith(setting)), None)
    for wanted in (MODELS_GPU if use_gpu() else MODELS_CPU):
        # exact name first, then quantized variants (ggml-small-q5_1.bin) but not the English-only ones
        exact = found.get(wanted)
        if exact:
            return exact
        variants = sorted(p for n, p in found.items() if n.startswith(wanted + '-') and '.en' not in n)
        if variants:
            return variants[0]
    rest = sorted(p for n, p in found.items() if 'for-tests' not in n)
    return rest[0] if rest else None


MEASURED_SPEED = {}  # model path -> seconds of work per second of audio, from the last transcription


def speed_factor():
    """Seconds of work per second of audio, to tell how long a transcription will take: what the last
    transcription on this computer took, or a typical figure (measured on a 4-core Intel i7: small 0.55,
    large-v3-turbo about 1.8)."""
    path = find_model() or ''
    if path in MEASURED_SPEED:
        return MEASURED_SPEED[path]
    model = os.path.basename(path)
    if use_gpu():
        return 0.15 if 'turbo' in model or 'small' in model or 'base' in model else 0.4
    return 1.8 if 'large' in model or 'medium' in model else 0.6


_VAD_SUPPORT = {}


def takes_vad(program):
    """True when this whisper.cpp has voice activity detection (--vad, from version 1.7.6)."""
    if program not in _VAD_SUPPORT:
        try:
            said = subprocess.run([program, '-h'], capture_output=True, text=True, timeout=20, stdin=subprocess.DEVNULL)
            _VAD_SUPPORT[program] = '--vad' in (said.stdout or '') + (said.stderr or '')
        except (OSError, subprocess.SubprocessError):
            _VAD_SUPPORT[program] = False
    return _VAD_SUPPORT[program]


def run_whisper(wav, out_base, language='auto', cancel=None, progress=None, threads=None, vad=None):
    """Transcribe a 16 kHz mono WAV with word timings; returns the path of the JSON written by whisper.cpp.
    cancel: a threading.Event that stops it; progress(percent) is called as it advances. vad: the voice activity
    model - only the parts with a voice are transcribed (times stay those of the whole sound)."""
    program = find_whisper()
    command = [program, '-m', find_model(), '-f', wav, '-l', language or 'auto', '-ml', '1', '-sow',
               '-oj', '-of', out_base, '-np', '-pp', '-t', str(threads or max(1, min(8, os.cpu_count() or 4)))]
    if not use_gpu():
        command.append('-ng')
    if vad and takes_vad(program):
        command += ['--vad', '-vm', vad]
    process = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                               stderr=subprocess.PIPE, text=True, errors='replace')
    tail = []

    def read_errors():
        for line in process.stderr:
            found = re.search(r'progress\s*=\s*(\d+)%', line)
            if found and progress:
                progress(int(found.group(1)))
            elif line.strip():
                tail[:] = (tail + [line.strip()])[-5:]
    reader = threading.Thread(target=read_errors, daemon=True)
    reader.start()
    while process.poll() is None:
        if cancel is not None and cancel.wait(0.5):
            process.terminate()
            try:
                process.wait(10)
            except subprocess.TimeoutExpired:
                process.kill()
            raise InterruptedError('cancelled')
        elif cancel is None:
            try:
                process.wait(0.5)
            except subprocess.TimeoutExpired:
                pass
    reader.join(5)
    if process.returncode != 0 or not os.path.isfile(out_base + '.json'):
        raise RuntimeError('whisper.cpp failed (%s): %s' % (process.returncode, ' | '.join(tail)[-300:]))
    return out_base + '.json'
