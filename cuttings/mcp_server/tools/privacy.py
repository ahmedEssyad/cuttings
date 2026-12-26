"""do_not_show."""

import json
import os

from mcp.server.mcpserver.exceptions import ToolError

from cuttings.mcp_server import app, privacy, state, transcripts
from cuttings.media import mentions


@app.server.tool(structured_output=False)
def do_not_show(action: str = 'list', name: str | None = None, aliases: list[str] | None = None,
                note: str | None = None) -> str:
    """People who must not appear in this project's video (for example a private person). action:
    'add' (name, plus aliases: other spellings, nicknames, the name in another script), 'remove', 'list',
    or 'check' (look again through everything already collected: titles, quotes, transcripts).
    Search results, read_article, transcribe, screenshot, capture_quote and cut_clip then flag mentions
    ("do-not-show"), and download skips flagged results unless include_flagged=True. Only names in text
    are checked: faces are not recognised. Use cut_clip(..., blur_faces=True) for footage where such a
    person may appear, and look at the frames."""
    action = (action or 'list').strip().lower()
    path = os.path.join(state.session.project_dir(), 'do_not_show.json')
    with state.session.files_lock:
        people = privacy.listed_people()
        if action in ('add', 'remove'):
            if not name or not mentions.fold_names(name):
                raise ToolError('Give the name.')
            key = mentions.fold_names(name)
            others = [p for p in people if mentions.fold_names(p['name']) != key]
            if action == 'add':
                old = next((p for p in people if mentions.fold_names(p['name']) == key), {})
                person = {'name': name.strip()[:120],
                          'aliases': sorted(set((old.get('aliases') or []) + [a.strip()[:120] for a in aliases or [] if a.strip()]))[:20],
                          'note': (note or old.get('note') or '')[:300]}
                people = others + [person]
            elif len(others) == len(people):
                raise ToolError('%s is not on the list.' % name)
            else:
                people = others
            transcripts.write_text(path, json.dumps(people, ensure_ascii=False, indent=1))
    if action == 'check':
        return privacy.check_collected(people)
    if action not in ('add', 'remove', 'list'):
        raise ToolError("action must be 'add', 'remove', 'list' or 'check'.")
    if not people:
        return 'The do-not-show list of project %s is empty.' % state.session.project
    lines = ['Do-not-show list of project %s (matched in text: titles, captions, articles, transcripts):' % state.session.project]
    for person in people:
        lines.append('- %s%s%s' % (person['name'], ' (also: %s)' % ', '.join(person['aliases']) if person.get('aliases') else '',
                                   ' - ' + person['note'] if person.get('note') else ''))
    if action == 'add':
        lines.append('Run do_not_show(action="check") to look through what was already collected.')
    return '\n'.join(lines)
