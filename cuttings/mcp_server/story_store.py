"""The project's story map (story.json): reading and writing it, the next id of each kind, and the sources its
entries cite - a news or post result, an article's address, a video in the project - with what is known of them
(site, publication date, the text kept by read_article or the video's transcript), so entries are checked
against them."""

import json
import os
import threading

from mcp.server.mcpserver.exceptions import ToolError

from cuttings.browser import shared_files
from cuttings.mcp_server import article_store, asset_checks, browsing, profiles, state, transcripts
from cuttings.research import text_dates, wiki

FILE = 'story.json'
PREFIXES = {'events': 'ev', 'people': 'p', 'positions': 'pos'}
_lock = threading.Lock()


def _path(project=None):
    return os.path.join(state.session.project_dir(project=project), FILE)


def load(project=None):
    story = shared_files.read_json(_path(project)) or {}
    for kind in PREFIXES:
        story.setdefault(kind, [])
    return story


def change(edit, project=None):
    """Apply edit(story) under a lock and save; returns what edit returned."""
    with _lock:
        story = load(project)
        result = edit(story)
        shared_files.write_json(_path(project), story)
        return result


def next_id(story, kind):
    prefix = PREFIXES[kind]
    used = [int(item['id'].split('-')[-1]) for item in story[kind] if item.get('id', '').startswith(prefix + '-')]
    return '%s-%d' % (prefix, max(used, default=0) + 1)


def source(ref):
    """{'ref', 'url', 'site', 'title', 'published', 'text' (an article's kept text) or 'words' (a transcript's
    timed words), 'read' (whether its text is known)} for a news/post id, an address or a video in the project.
    Raises ToolError for a reference that names nothing."""
    ref = str(ref or '').strip()
    if not ref:
        raise ToolError('A source is needed: a news-... or post-... id, an article address, or a video in the project.')
    found = {'ref': ref, 'url': None, 'site': None, 'title': None, 'published': None, 'text': None, 'words': None}
    record = None
    if not ref.startswith(('http://', 'https://')):
        try:
            record = state.session.result(ref)
        except ToolError:
            record = None
    entry = None
    if record is None and not ref.startswith(('http://', 'https://')):
        entry = asset_checks.find_entry(state.session.manifest(), ref)
        if entry is None:
            raise ToolError('%r is no result, address or file of this project.' % ref)
    if entry is not None:
        found.update(url=entry.get('source_url') or entry.get('page'), site=entry.get('site') or entry.get('channel'),
                     title=entry.get('title'), published=entry.get('published'))
        data = transcripts.load_transcript(entry['file']) if entry.get('type') == 'video' else None
        found['words'] = (data or {}).get('words')
        found['read'] = bool(found['words'])
        return found
    url = (record.get('link') or record.get('url')) if record else ref
    kept = state.session.articles.get(url) or article_store.load(url)
    fields = (kept[2] if kept and len(kept) > 2 else None) or {}
    found.update(url=fields.get('url') or url, site=fields.get('site') or (record or {}).get('source') or
                 (record or {}).get('site') or (record or {}).get('handle'),
                 title=fields.get('title') or (record or {}).get('title'),
                 published=_first_published(fields.get('published'), (record or {}).get('published')),
                 text=kept[1] if kept else ((record or {}).get('text') if (record or {}).get('type') == 'post' else None))
    found['read'] = bool(found['text'])
    return found


def _first_published(page, listed):
    day = text_dates.first_published(page, listed)[0]
    return day.isoformat() if day else None


def read_refs(story):
    """The sources of the events whose text is kept (read_article, a transcript)."""
    read = set()
    for ref in set(s['ref'] for e in story['events'] for s in e.get('sources') or []):
        try:
            if source(ref)['read']:
                read.add(ref)
        except ToolError:
            pass
    return read


def stored(found):
    """What an entry keeps of its source (not its text)."""
    return dict((k, found[k]) for k in ('ref', 'url', 'site', 'title', 'published') if found.get(k))


def wikidata_roles(name, wikidata_id=None):
    """(Q-id, [{'role', 'since', 'until', 'source'}]) of the offices a person held, from Wikidata."""
    language = (state.session.language or profiles.read_profile().get('language') or 'en').split('-')[0]
    if not wikidata_id:
        options = []
        for asked in dict.fromkeys([language, 'en']):     # a name written in another script than the language
            options = wiki.candidates(browsing.fetch_json(wiki.entity_search_url(name, asked)))
            if options:
                break
        if not options:
            raise ToolError('Nothing on Wikidata is called %r: give role, since and until yourself.' % name)
        wikidata_id = options[0][0]
    entity = (browsing.fetch_json(wiki.ENTITY_URL % wikidata_id).get('entities') or {}).get(wikidata_id) or {}
    held = wiki.positions_held(entity)
    if not held:
        return wikidata_id, []
    labels = browsing.fetch_json(wiki.labels_url(sorted(set(h['id'] for h in held)), language)).get('entities') or {}
    roles = []
    for item in held:
        role = wiki.label(labels.get(item['id']) or {}, language)
        if role:
            roles.append({'role': role, 'since': (item['start'] or '')[:10] or None,
                          'until': (item['end'] or '')[:10] or None, 'source': 'Wikidata %s' % wikidata_id})
    return wikidata_id, roles


def dumps(value):
    return json.dumps(value, ensure_ascii=False)
