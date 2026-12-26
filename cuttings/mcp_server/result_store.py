"""Search results that last. Every result a search returns is kept in the project (results.json) with a small
thumbnail (thumbs/<id>.jpg), and every search in searches.json: a page can show the results as cards, an id
still works after the tools restart, and the searches of a folder can be shown and made again."""
import datetime
import json
import os
import re

from cuttings.mcp_server import safety, state, transcripts
from cuttings.media import rights, timed_words
from cuttings.search import google_links

RESULTS, SEARCHES, THUMBS = 'results.json', 'searches.json', 'thumbs'
KEEP_RESULTS, KEEP_SEARCHES = 3000, 300
THUMB_SIDE = 480
NOT_KEPT = ('cached_file', 'file')        # of this run only
FIELDS = ('title', 'site', 'width', 'height', 'format', 'duration', 'channel', 'published', 'age', 'snippet',
          'license_hint', 'author', 'license', 'license_url', 'query', 'search', 'also_on', 'thumbnail',
          'thumbnail_url', 'details', 'similar_to', 'official', 'site_name', 'handle', 'text', 'counts', 'media',
          'post')


def public(record):
    """A result as data: its fields under fixed names, whatever kind it is. page: the page a person opens (an
    image's source page, the video's page, the article); url: the media itself (the picture's address, the
    video's address); address_pending: Google has not said yet where the result is."""
    kind = record.get('type')
    address = record.get('link' if kind == 'news' else 'url')
    pending = google_links.is_google_link(address)
    data = {'id': record.get('id'), 'kind': kind,
            'page': record.get('page') if kind == 'image' else None if pending else address,
            'url': None if kind == 'news' or pending else address,
            'source': record.get('source') if kind == 'news' else None,
            'rights': rights.label(record), 'do_not_show': record.get('do_not_show') or None,
            'address_pending': pending or None, 'saved_file': record.get('file')}
    data.update((key, record.get(key)) for key in FIELDS)
    return dict((key, value) for key, value in data.items() if value not in (None, '', []))


def _path(name, project=None):
    return os.path.join(state.session.project_dir(project=project), name)


def _read(name, empty, project=None):
    try:
        with open(_path(name, project), encoding='utf-8') as f:
            found = json.load(f)
        return found if isinstance(found, type(empty)) else empty
    except (IOError, OSError, ValueError):
        return empty


def _write(name, value, project=None):
    from cuttings.mcp_server import app   # app imports state, which imports the session
    transcripts.write_text(_path(name, project), json.dumps(value, ensure_ascii=False, default=app.json_default))


def save_thumbnail(record, picture):
    """Keep a small JPEG of a result (picture: PIL) as thumbs/<id>.jpg; the record says where."""
    try:
        small = picture.convert('RGB')
        small.thumbnail((THUMB_SIDE, THUMB_SIDE))
        path = os.path.join(state.session.project_dir(THUMBS), '%s.jpg' % record['id'])
        small.save(path, 'JPEG', quality=82)
        record['thumbnail'] = path
    except Exception:
        pass
    return record.get('thumbnail')


def keep(records, project=None):
    """Write the records to the project's results (new ones added, known ones updated)."""
    records = [r for r in records if r.get('id')]
    if not records:
        return
    with state.session.files_lock:
        kept = _read(RESULTS, {}, project)
        for record in records:
            kept.pop(record['id'], None)
            kept[record['id']] = dict((k, v) for k, v in record.items() if k not in NOT_KEPT)
        for old in list(kept)[:max(0, len(kept) - KEEP_RESULTS)]:
            gone = kept.pop(old)
            if gone.get('thumbnail'):
                state.session.images.remove_file(gone['thumbnail'])
        _write(RESULTS, kept, project)


def restore(id_or_address):
    """The record of a result kept in the project - by its id (of this or an earlier run) or by its address
    (the picture's, the page's, the video's, the article's) - back among the session's results, or None."""
    wanted = (id_or_address or '').strip()
    if not wanted:
        return None
    kept = _read(RESULTS, {})
    record = kept.get(wanted)
    if record is None and wanted.startswith('http'):
        same = wanted.split('#')[0].rstrip('/')
        record = next((r for r in reversed(list(kept.values()))
                       if any((r.get(k) or '').split('#')[0].rstrip('/') == same for k in ('url', 'page', 'link'))), None)
        if record is not None and record['id'] in state.session.results:
            return state.session.results[record['id']]
    if record is None:
        return None
    state.session.results[record['id']] = record
    return record


PICTURE_ADDRESS = re.compile(r'\.(jpe?g|png|webp|gif|avif|bmp)(\?|$)', re.I)
DOCUMENT_ADDRESS = re.compile(r'\.(pdf|md|markdown|txt|rst|rtf|csv|docx?|pptx?|xlsx?|odt|epub)(\?|$)', re.I)


def from_address(address, kind=None):
    """(record, why not) for an address that no search of the project gave: a picture or a document when the
    address ends like one (or kind='image' / 'document': the page it is on says so), else a video (a page of
    a video site). It gets an id like any result."""
    address = (address or '').strip()
    problem = safety.url_problem(address)
    if problem:
        return None, problem
    plain = address.split('#')[0]
    kind = kind or ('image' if PICTURE_ADDRESS.search(plain) else 'document' if DOCUMENT_ADDRESS.search(plain)
                    else 'video')
    record = {'type': kind, 'url': address, 'page': address if kind == 'video' else '',
              'site': safety.host_of(address), 'title': '', 'query': None, 'given_by': 'address',
              'license_hint': 'unknown - check before use'}
    state.session.new_id({'image': 'img', 'document': 'doc'}.get(kind, 'vid'), record)
    keep([record])
    return record, None


def all_records(project=None):
    return list(_read(RESULTS, {}, project).values())


def log_search(tool, arguments, records, note=None):
    """Record a search of the project: {'id': 's-<run><n>', 'tool', 'arguments' (to make it again), 'query',
    'time', 'results': ids}. Sets each record's 'search'; returns the search's id."""
    with state.session.ids_lock:
        state.session.counters['search'] = state.session.counters.get('search', 0) + 1
        search = 's-%s%d' % (state.session.tag, state.session.counters['search'])
    for record in records:
        record['search'] = search
    entry = {'id': search, 'tool': tool, 'query': arguments.get('query'),
             'arguments': dict((k, v) for k, v in arguments.items() if v not in (None, False, '')),
             'time': datetime.datetime.now().isoformat(timespec='seconds'), 'results': [r['id'] for r in records],
             'note': note}
    with state.session.files_lock:
        _write(SEARCHES, (_read(SEARCHES, []) + [entry])[-KEEP_SEARCHES:])
    keep(records)
    return search


def searches(project=None):
    return _read(SEARCHES, [], project)


def keys(record):
    """What makes two results the same one: the address (Google's own redirect links change with every
    search, so they do not count), and the title with its site."""
    found = []
    for key in ('url', 'link', 'image_link'):
        address = record.get(key)
        if address and not google_links.is_google_link(address):
            found.append(address.split('#')[0].rstrip('/'))
    title = timed_words.fold(record.get('title') or record.get('image_description') or '')
    if len(title) >= 12:
        found.append('t:%s|%s' % (title, timed_words.fold(record.get('source') or record.get('site') or '')))
    return found


NOT_THE_SEARCH = ('limit', 'more', 'save')


def shown_before(tool, asked):
    """keys() of what a search with these very words and filters has already given in this project."""
    def same(arguments):
        return dict((k, v) for k, v in (arguments or {}).items() if v not in (None, False, '') and k not in NOT_THE_SEARCH)
    ids = set()
    for entry in searches():
        if entry.get('tool') == tool and same(entry.get('arguments')) == same(asked):
            ids.update(entry.get('results') or [])
    kept, seen = _read(RESULTS, {}), set()
    for one in ids:
        seen.update(keys(kept.get(one) or {}))
    return seen
