"""Articles read with read_article, kept in the project (articles/): the text a quote, a date or a position was
taken from stays checkable after the server restarts, and the next read of the same address costs no page load.
One JSON file per article (its final address hashed); index.json maps every address it was asked under to it."""

import datetime
import hashlib
import json
import os

from cuttings.browser import shared_files
from cuttings.mcp_server import state

FOLDER = 'articles'


def _folder(project=None):
    return state.session.project_dir(FOLDER, project=project)


def _key(url):
    return hashlib.sha1((url or '').encode('utf-8')).hexdigest()[:16]


def save(urls, header, text, fields, project=None):
    """Keeps the article under each of its addresses (asked, final). Never raises: keeping it is a help."""
    try:
        folder = _folder(project)
        main = _key(fields.get('url') or urls[0])
        with open(os.path.join(folder, main + '.json'), 'w', encoding='utf-8') as f:
            json.dump({'header': header, 'text': text, 'fields': fields,
                       'read_at': datetime.datetime.now().isoformat(timespec='seconds')}, f, ensure_ascii=False)
        index = (shared_files.read_json(os.path.join(folder, 'index.json')) or {})
        index.update((url, main) for url in urls if url)
        shared_files.write_json(os.path.join(folder, 'index.json'), index)
    except (OSError, ValueError, TypeError):
        pass


def load(url, project=None):
    """(header, text, fields, read_at) of an article kept in the project, or None."""
    try:
        folder = _folder(project)
        main = (shared_files.read_json(os.path.join(folder, 'index.json')) or {}).get(url)
        if not main:
            return None
        with open(os.path.join(folder, main + '.json'), encoding='utf-8') as f:
            kept = json.load(f)
        return kept['header'], kept['text'], kept.get('fields') or {}, kept.get('read_at')
    except (OSError, ValueError, KeyError, TypeError):
        return None
