"""A Google search made earlier today in this project is not sent again: its results are kept for the day
(.same_day/<day>-<key>.json in the project) and given back with their ids. A timeline run twice, or after a
stop, asks Google only for what it has not asked yet today. Files of other days are removed."""

import datetime
import hashlib
import json
import os

from cuttings.mcp_server import state, transcripts

FOLDER = '.same_day'


def _key(kind, asked):
    text = json.dumps([kind, asked], sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha1(text.encode('utf-8')).hexdigest()[:16]


def _path(kind, asked):
    return os.path.join(state.session.project_dir(FOLDER),
                        '%s-%s.json' % (datetime.date.today().isoformat(), _key(kind, asked)))


def get(kind, asked):
    """(records, 'HH:MM' when they were found) of the same search made today, or None."""
    try:
        with open(_path(kind, asked), encoding='utf-8') as f:
            kept = json.load(f)
        return kept['records'], kept['at']
    except (IOError, OSError, ValueError, KeyError, TypeError):
        return None


def put(kind, asked, records):
    """Keep a search's results for the rest of the day; files of earlier days are removed."""
    folder = state.session.project_dir(FOLDER)
    today = datetime.date.today().isoformat()
    for name in os.listdir(folder):
        if not name.startswith(today):
            try:
                os.remove(os.path.join(folder, name))
            except OSError:
                pass
    try:
        transcripts.write_text(_path(kind, asked), json.dumps(
            {'at': datetime.datetime.now().strftime('%H:%M'), 'records': records}, ensure_ascii=False, default=str))
    except (IOError, OSError, TypeError, ValueError):
        pass


def search(kind, asked, run, fresh=False):
    """(records, 'HH:MM' or None): today's results of this search, else run() (kept for the day when it found
    any - an empty answer may be a passing refusal)."""
    if not fresh:
        kept = get(kind, asked)
        if kept is not None:
            return kept
    records = run()
    if records:
        put(kind, asked, records)
    return records, None
