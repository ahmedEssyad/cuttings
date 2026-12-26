"""Short, shell-safe file names asked for with download(name=...): 'src' -> videos/src.mp4, the next one
src-2.mp4. The saved file is renamed and its manifest entry follows (a client renamed '2.OpenAI CEO on Where AI
Takes Us Next [oXqDllZfe5g].mp4' to src.mp4 by hand: brackets and spaces are awkward in shells)."""

import os
import re

from mcp.server.mcpserver.exceptions import ToolError

from cuttings.mcp_server import state

MAX_LENGTH = 60


def safe(name):
    """The name as a file name stem: letters, digits, '-', '_' and '.' only (others become '-'), no ending.
    Raises ToolError when nothing is left."""
    stem = os.path.splitext(os.path.basename(str(name or '').strip()))[0] if re.search(
        r'\.(mp4|mov|webm|mkv|m4a|mp3|jpe?g|png|webp|gif|pdf|md|txt)$', str(name or ''), re.I) else str(name or '').strip()
    stem = re.sub(r'[^A-Za-z0-9._-]+', '-', stem).strip('-.')[:MAX_LENGTH].strip('-.')
    if not stem:
        raise ToolError('name must have letters or digits (e.g. name="src"): it is used as the file name.')
    return stem


def _free(folder, stem, ending, taken):
    """stem + ending in folder, or stem-2, stem-3...: never a file that is there or was just given."""
    count = 1
    while True:
        candidate = os.path.join(folder, '%s%s%s' % (stem, '' if count == 1 else '-%d' % count, ending))
        if candidate not in taken and not os.path.exists(candidate):
            return candidate
        count += 1


def _saved_file(item, project):
    """The file of the newest manifest entry of this id."""
    for entry in reversed(state.session.manifest(project)):
        if entry.get('id') == item and entry.get('file'):
            return entry['file']
    return None


def apply(lines, name, project):
    """Renames each file saved in this download ('<id>: saved <path>' lines, in order) to name, name-2...;
    returns the lines with the new paths. Files that were already in the project keep their names."""
    stem, renamed, taken = safe(name), {}, set()
    for line in lines:
        found = re.match(r'^([a-z]+-[a-z0-9]+): saved ', line)
        old = found and _saved_file(found.group(1), project)
        if not old or not os.path.isfile(old) or old in renamed:
            continue
        folder, ending = os.path.dirname(old), os.path.splitext(old)[1]
        new = _free(folder, stem, ending, taken)
        os.rename(old, new)
        taken.add(new)
        renamed[old] = new
        ready_old = None
        for entry in state.session.manifest(project):
            if entry.get('file') == old and entry.get('video_ready'):
                ready_old = entry['video_ready']
        if ready_old and os.path.isfile(ready_old):    # '<name> (2400px).jpg' next to it follows
            ready_new = os.path.join(folder, os.path.splitext(os.path.basename(new))[0] +
                                     os.path.basename(ready_old)[len(os.path.splitext(os.path.basename(old))[0]):])
            os.rename(ready_old, ready_new)
            renamed[ready_old] = ready_new
        try:
            record = state.session.result(found.group(1))
            if record is not None and record.get('file') == old:
                record['file'] = new
        except ToolError:
            pass

    def change(entries):
        for entry in entries:
            for key in ('file', 'video_ready'):
                if entry.get(key) in renamed:
                    entry[key] = renamed[entry[key]]
        return entries
    if renamed:
        state.session.change_manifest(change, project)
    out = []
    for line in lines:
        for old, new in renamed.items():
            line = line.replace(old, new)
        out.append(line)
    return out
