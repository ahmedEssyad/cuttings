"""Saving documents (PDF, Markdown, text, office files) into the project's documents folder."""
import os
import re
import tempfile
from urllib.parse import unquote, urlparse

from cuttings.capture import embedded_documents
from cuttings.mcp_server import failures, safety, state

WORKERS = 4
PAGE_START = re.compile(rb'^\s*(<!doctype html|<html)', re.I)


PLAIN_NAMES = ('download', 'file', 'document', 'doc', 'index', 'view', 'get', 'attachment', 'export', 'print')


def file_name(record):
    """'<the name in its address>.<ending>' for a document; the title its page gives it when the address
    names nothing ('download.pdf', '4821.pdf')."""
    kind = embedded_documents.ending(record['url']) or 'txt'
    stem = unquote(os.path.basename(urlparse(record['url']).path)).rsplit('.', 1)[0]
    if record.get('title') and (stem.lower() in PLAIN_NAMES or not re.search(r'[^\W\d_]{3}', stem)):
        stem = record['title']
    stem = state.session.images.sanitize_filename(stem or '')[:80].strip(' .') or 'document'
    return '%s.%s' % (stem, kind)


def wrong_content(kind, start, content_type):
    """Why what came is not the document asked for (a page saying 'not found', a sign-in page), or None."""
    if kind == 'pdf':
        return None if b'%PDF-' in start[:1024] else 'the site sent something else than a PDF (a page?)'
    if 'text/html' in (content_type or '').lower() and kind != 'md' or PAGE_START.match(start):
        return 'the site sent a web page, not the file'
    return None


def _fetch(record, folder, max_bytes):
    """(temporary file, None) or (None, why not)."""
    problem = safety.url_problem(record['url'])
    if problem:
        return None, 'refused: %s' % problem
    kind, path = embedded_documents.ending(record['url']), None
    try:
        reply = state.session.images.open_url(record['url'], None, 20, retries=1)
        try:
            handle, path = tempfile.mkstemp(suffix='.part', dir=folder)
            start, total = b'', 0
            with os.fdopen(handle, 'wb') as output:
                while True:
                    chunk = reply.read(65536)
                    if not chunk:
                        break
                    start = start or chunk
                    total += len(chunk)
                    if total > max_bytes:
                        raise ValueError('larger than max_size_mb')
                    output.write(chunk)
            wrong = 'the file is empty' if not total else wrong_content(kind, start, reply.headers.get('Content-Type'))
        finally:
            reply.close()
        if wrong:
            raise ValueError(wrong)
        return path, None
    except Exception as e:
        if path:
            state.session.images.remove_file(path)
        return None, str(e) if isinstance(e, ValueError) else failures.plain_error(e)


def save_documents(documents, project, job, progress, max_size_mb):
    """{position: lines}. Fetched WORKERS at a time; numbered and recorded in the order of the ids."""
    folder = state.session.project_dir('documents', project)
    known = dict((e.get('source_url'), e) for e in state.session.manifest(project)
                 if e.get('type') == 'document' and e.get('file') and os.path.isfile(e['file']))
    max_bytes = max(1, int(max_size_mb)) * 1024 * 1024

    def fetch(entry):
        position, item, record, flagged = entry
        if job is not None and job.cancel.is_set():
            return None, 'not started (cancelled)'
        if record['url'] in known:
            return None, 'not saved again - already in the project as %s' % known[record['url']]['file']
        progress.update(item, '%s: fetching' % item)
        return _fetch(record, folder, max_bytes)

    lines = {}
    with state.ProjectPool(max_workers=WORKERS, thread_name_prefix='cuttings-documents') as pool:
        fetched = list(pool.map(fetch, documents))
    for (position, item, record, flagged), (temp, why) in zip(documents, fetched):
        progress.finished(item)
        if not temp:
            lines[position] = ['%s: %s' % (item, why if why.startswith('not ') else 'not saved - %s' % why)]
            continue
        with state.session.files_lock:
            number = state.session.next_number(folder)
            final = os.path.join(folder, '%d.%s' % (number, file_name(record)))
            os.replace(temp, final)
            os.chmod(final, 0o644)        # a temporary file is private; the project's files are not
        record['file'] = final
        entry = {'type': 'document', 'id': item, 'file': final, 'source_url': record['url'],
                 'page': record.get('found_on'), 'found_on': record.get('found_on'), 'site': record.get('site'),
                 'title': record.get('title'), 'format': embedded_documents.ending(record['url']),
                 'bytes': os.path.getsize(final), 'query': record.get('query'),
                 'license_hint': record.get('license_hint') or 'unknown - check before use',
                 'do_not_show': flagged or None}
        state.session.add_to_manifest(entry, project)
        known[record['url']] = entry
        lines[position] = ['%s: saved %s' % (item, final)]
    return lines
