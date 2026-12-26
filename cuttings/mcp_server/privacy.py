"""The do-not-show list: names in text only, never faces."""

import json
import os

from cuttings.mcp_server import formatting, state
from cuttings.media import mentions


# ------------------------------------------------------------------ do-not-show list
def listed_people(project=None):
    """The project's do-not-show list: [{'name', 'aliases', 'note'}]."""
    try:
        with open(os.path.join(state.session.project_dir(project=project), 'do_not_show.json'), encoding='utf-8') as f:
            people = json.load(f)
        return [p for p in people if isinstance(p, dict) and p.get('name')] if isinstance(people, list) else []
    except (IOError, OSError, ValueError):
        return []


def flags(*texts, project=None):
    """Names of listed people mentioned in any of texts (sorted), or []."""
    people = listed_people(project)
    if not people:
        return []
    return sorted(mentions.mentions('\n'.join(t for t in texts if isinstance(t, str)), people))


def flag_note(names):
    return '  [do-not-show: %s]' % ', '.join(names) if names else ''


def record_flags(record, project=None):
    return flags(*(record.get(key) for key in ('title', 'snippet', 'channel', 'source', 'page', 'url', 'link')),
                  project=project)


def check_collected(people):
    """Assets in the manifest and transcripts that mention a listed person."""
    if not people:
        return 'The do-not-show list is empty: add names first.'
    lines = []
    for entry in state.session.manifest():
        names = mentions.mentions('\n'.join(str(entry.get(k) or '') for k in
                                               ('title', 'page_title', 'quote', 'channel', 'source_url', 'page', 'query')), people)
        if names or entry.get('do_not_show'):
            lines.append('- %s %s: %s' % (entry.get('type'), entry.get('file'), ', '.join(sorted(set(names) | set(entry.get('do_not_show') or [])))))
    folder = state.session.project_dir('transcripts')
    for name in sorted(os.listdir(folder)):
        if not name.endswith('.json'):
            continue
        try:
            with open(os.path.join(folder, name), encoding='utf-8') as f:
                data = json.load(f)
        except (IOError, OSError, ValueError):
            continue
        times = mentions.mention_times([tuple(w) for w in data.get('words') or []], people)
        for person, moments in sorted(times.items()):
            lines.append('- said in %s: %s at %s' % (os.path.basename(data.get('source') or name), person,
                                                    ', '.join(formatting.clock(t) for t in moments[:20])))
    if not lines:
        return 'Nothing collected in project %s mentions the %d listed name(s). (Text only: faces in pictures ' \
               'and videos are not checked; look at them.)' % (state.session.project, len(people))
    return '\n'.join(['Mentions of do-not-show names in project %s:' % state.session.project] + lines +
                     ['Text only: faces in pictures and videos are not checked.'])
