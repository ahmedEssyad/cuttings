"""The project's notes.md."""

import io
import os

from cuttings.mcp_server import state


# ------------------------------------------------------------------ project notes
NOTES_SECTIONS = ('Story angle', 'Numbers checked', 'Open questions')
MAX_NOTES_CHARS = 50000


def notes_path(project=None):
    return os.path.join(state.session.project_dir(project=project), 'notes.md')


def read_notes(project=None):
    try:
        with io.open(notes_path(project), encoding='utf-8') as f:
            return f.read()
    except (IOError, OSError):
        return ''
