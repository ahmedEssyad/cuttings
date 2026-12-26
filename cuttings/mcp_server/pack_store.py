"""The source pack of a project (source_pack.json): the script's lines, what was found for each and what was
chosen. A line's status is never stored: it is worked out from the files and claims each time (pack_status)."""

import os
import threading

from mcp.server.mcpserver.exceptions import ToolError

from cuttings.browser import shared_files
from cuttings.mcp_server import pack_pictures, state

FILE = 'source_pack.json'
_lock = threading.Lock()


def path(project=None):
    return os.path.join(state.session.project_dir(project=project), FILE)


def load(project=None):
    """The project's pack, or None when none was started."""
    pack = shared_files.read_json(path(project))
    return pack if pack.get('lines') else None


def needed():
    pack = load()
    if pack is None:
        raise ToolError('No source pack in project %s yet: source_pack(action="start", script="...") first.'
                        % state.session.project)
    return pack


def change(edit, project=None):
    """Apply edit(pack) to the saved pack, one caller at a time; returns what edit returned."""
    with _lock:
        pack = shared_files.read_json(path(project))
        result = edit(pack)
        shared_files.write_json(path(project), pack)
        return result


def line_by_id(pack, line_id):
    return next((l for l in pack.get('lines') or [] if l['id'] == line_id), None)


def begin(items, subject=None, kind=None, title=None):
    """Save the script's lines. A line whose words are the same as before keeps what was found and chosen for
    it, wherever it moved; saying that it is about something else searches it again. An article's lines are its
    sections (kind, title: pack_text.read). Returns (the lines kept, the lines new)."""
    items = [dict(item, text=str(item.get('text') or '').strip()) for item in items]
    items = [item for item in items if item['text']]
    if not items:
        raise ToolError('The script has no line with words in it.')

    def edit(pack):
        before = {}
        for line in pack.get('lines') or []:
            before.setdefault(_same(line['text']), []).append(line)
        same_subject = subject is None or subject == pack.get('subject')
        lines, kept = [], 0
        for item in items:
            old = (before.get(_same(item['text'])) or [None]).pop(0) if before.get(_same(item['text'])) else None
            if old is None:
                pack['last_id'] = pack.get('last_id', 0) + 1
                line = {'id': 'line-%d' % pack['last_id'], 'candidates': [], 'chosen': []}
            else:
                line, kept = old, kept + 1
            about = item['about'] if 'about' in item else line.get('about')
            if old is not None and (about != line.get('about') or (about is None and not same_subject)):
                line.update(candidates=[], searched=False, wider=False, paused=None)
            line.update(text=item['text'], about=about, shots=item.get('shots', line.get('shots')), title=item.get('title'))
            if item.get('pictures'):
                _show(line, item['pictures'])
            if item.get('assets'):
                line.update(chosen=[str(ref) for ref in item['assets']], picked=True)
            lines.append(line)
        pack.update(version=1, lines=lines, kind=kind or 'script', title=title, subject=subject if subject is not None else pack.get('subject'))
        return kept, len(lines) - kept
    return change(edit)


def show(wanted):
    """Say what lines show: {line number: [things to search pictures of]}. A line whose things changed is
    searched again."""
    def edit(pack):
        for number, pictures in wanted.items():
            if not str(number).isdigit() or not 1 <= int(number) <= len(pack['lines']):
                raise ToolError('pictures is {"1": ["...", "..."], ...}, for lines 1 to %d; not %r.' % (len(pack['lines']), number))
            _show(pack['lines'][int(number) - 1], pictures)
    change(edit)


def _show(line, pictures):
    pictures = pack_pictures.cleaned(pictures)
    if pictures != (line.get('pictures') or []):
        line.update(pictures=pictures, candidates=[], asked=[], searched=False, wider=False, paused=None)


def _same(text):
    """What makes two versions of a line the same line: its exact words and figures, not its spacing."""
    return ' '.join(str(text).split())


def item(line):
    """A pack's line as the line tools take it."""
    return {'text': line['text'], 'about': line.get('about'), 'shots': line.get('shots')}
