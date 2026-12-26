"""Tests never reach the computer's real Google browser, signed-in sites, lanes or logs: set before any module is imported
(google_browser reads them at import)."""
import os
import tempfile

os.environ['CUTTINGS_GOOGLE_BROWSER'] = '0'
os.environ['CUTTINGS_GOOGLE_HOME'] = tempfile.mkdtemp(prefix='cuttings-test-google-')

os.environ['CUTTINGS_ACCOUNTS_HOME'] = tempfile.mkdtemp(prefix='cuttings-test-accounts-')

# no voice activity model download: transcription tests fake whisper
os.environ['CUTTINGS_VAD_MODEL'] = 'off'
