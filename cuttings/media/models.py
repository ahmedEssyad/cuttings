"""The face and text detection models: downloaded once, checked by SHA-256."""

import hashlib
import os
import tempfile
import threading
import urllib.request


# YuNet, OpenCV's small face detector (MIT licence): finds where faces are, not whose they are.
FACE_MODEL_URL = ('https://github.com/opencv/opencv_zoo/raw/main/models/face_detection_yunet/'
                  'face_detection_yunet_2023mar.onnx')
FACE_MODEL_SHA256 = '8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4'
FACE_MODEL_LOCK = threading.Lock()


def _checked_model(setting, file_name, url, sha256, what, download=True, opener=None):
    """Path of a model file: the environment variable `setting`, or downloaded once into
    ~/.cache/cuttings and checked against its known SHA-256 (a changed file is refused)."""
    configured = os.environ.get(setting)
    if configured:
        return os.path.expanduser(configured)
    path = os.path.expanduser('~/.cache/cuttings/' + file_name)
    with FACE_MODEL_LOCK:
        if os.path.isfile(path):
            return path
        if not download:
            return None
        os.makedirs(os.path.dirname(path), exist_ok=True)
        data = (opener or urllib.request.build_opener()).open(url, timeout=60).read(8 * 1024 * 1024)
        if hashlib.sha256(data).hexdigest() != sha256:
            raise RuntimeError('the %s downloaded from %s is not the expected file' % (what, url))
        handle, temp = tempfile.mkstemp(dir=os.path.dirname(path), suffix='.part')
        with os.fdopen(handle, 'wb') as f:
            f.write(data)
        os.replace(temp, path)
        return path


def face_model(download=True, opener=None):
    """Path of the YuNet face detector (CUTTINGS_FACE_MODEL, or downloaded once and checked)."""
    return _checked_model('CUTTINGS_FACE_MODEL', 'face_detection_yunet_2023mar.onnx', FACE_MODEL_URL, FACE_MODEL_SHA256,
                          'face model', download, opener)


# PP-OCRv3 "DB" text detector (Apache-2.0, OpenCV's model zoo): finds where text is in a picture -
# burned-in captions, name bars, tickers - without reading it.
TEXT_MODEL_URL = ('https://github.com/opencv/opencv_zoo/raw/main/models/text_detection_ppocr/'
                  'text_detection_en_ppocrv3_2023may.onnx')
TEXT_MODEL_SHA256 = '03f550c6b406fda8bf54bd8327815f6c7e2edd98cea02348c93d879254366587'


def text_model(download=True, opener=None):
    """Path of the text detector (CUTTINGS_TEXT_MODEL, or downloaded once and checked)."""
    return _checked_model('CUTTINGS_TEXT_MODEL', 'text_detection_en_ppocrv3_2023may.onnx', TEXT_MODEL_URL,
                          TEXT_MODEL_SHA256, 'text detection model', download, opener)


# Silero VAD v5.1.2 in whisper.cpp's format (MIT licence): which parts of a sound hold a voice. whisper is given
# only those, so music or noise alone gives no words instead of made-up ones (an instrument clip came back as
# Khmer gibberish after 2 minutes; with it: nothing, in 1.4 s).
VAD_MODEL_URL = 'https://huggingface.co/ggml-org/whisper-vad/resolve/main/ggml-silero-v5.1.2.bin'
VAD_MODEL_SHA256 = '29940d98d42b91fbd05ce489f3ecf7c72f0a42f027e4875919a28fb4c04ea2cf'


def vad_model(download=True, opener=None):
    """Path of the voice activity model for whisper.cpp (CUTTINGS_VAD_MODEL, or downloaded once and checked);
    None with CUTTINGS_VAD_MODEL=off (whisper then reads the whole sound)."""
    if os.environ.get('CUTTINGS_VAD_MODEL', '').strip().lower() == 'off':
        return None
    return _checked_model('CUTTINGS_VAD_MODEL', 'ggml-silero-v5.1.2.bin', VAD_MODEL_URL, VAD_MODEL_SHA256,
                          'voice activity model', download, opener)
