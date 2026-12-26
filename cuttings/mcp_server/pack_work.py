"""The source pack's two jobs: looking for material for its lines, and saving the chosen shots."""

import os
import threading

from cuttings.mcp_server import (
    asset_checks, candidates, config, jobs, line_reports, pack_files, pack_pictures, pack_status, pack_store, privacy, result_store, state)
from cuttings.mcp_server.saving import batch

PER_LINE = 6
NOTHING_THERE = ('No official website known', 'Nothing on Wikidata')     # asking again gives the same answer
_working = set()                # (project, 'search' | 'build') running now in this server
_working_lock = threading.Lock()


def claim_work(kind, project):
    """True when this project's work of that kind was free; it is the caller's until free_work."""
    with _working_lock:
        if (project, kind) in _working:
            return False
        _working.add((project, kind))
        return True


def free_work(kind, project):
    with _working_lock:
        _working.discard((project, kind))


# ------------------------------------------------------------------ looking for material
def search(job=None):
    """Look for material for every line not searched yet that is short of shots. A search that was refused or
    failed (a CAPTCHA, a pause) leaves its line to be tried by the next start; the others go on. Returns lines."""
    out, cache = {}, {}
    _look(job, cache, out)
    if cache.pop(candidates.BUSY, None):            # Commons was too busy: once more at the end, for what it left
        _look(job, cache, out)
    return ['%d. %s' % found for found in sorted(out.items())] + ['source_pack() shows what was found, line by line.']


def _look(job, cache, out):
    tried = set()
    while not (job is not None and job.cancel.is_set()):
        pack = pack_store.load() or {'lines': []}        # read again each time: the script may have changed
        line = next((l for l in pack['lines'] if not l.get('searched') and l['id'] not in tried), None)
        if line is None:
            break
        tried.add(line['id'])
        number = pack['lines'].index(line) + 1
        if job is not None:
            job.progress = 'line %d of %d' % (number, len(pack['lines']))
        out[number] = _search_line(pack, number - 1, cache)


def _search_line(pack, position, cache):
    line, item = pack['lines'][position], pack_store.item(pack['lines'][position])
    ctx = line_reports.context(pack.get('subject'))
    if line.get('pictures'):
        found, asked = pack_pictures.look(line, line_reports.said_about(item, line['text'], ctx)[0], cache)
        every = set(c['id'] for c in line['candidates']) | set(f['id'] for f in found if f.get('id'))
        return _keep(line, found, '%d found' % len(every), searched=True, asked=asked)
    entries, searched, wider = pack_status.saved_files(), False, bool(line.get('wider'))
    used = pack_status.taken_by([r for l in pack['lines'] if l is not line for r in l['chosen']], entries)
    for index, earlier in enumerate(pack['lines'][:position], 1):    # what earlier lines take is not this one's
        line_reports.coverage_row(index, pack_store.item(earlier), ctx, used)
    row = line_reports.coverage_row(position + 1, item, ctx, used)
    if not row['needs']['entities']:
        found, said = [], 'names nobody the profile lists: say what it is about ("about"), or choose its shots by eye'
    elif len(row['assigned']) >= row['need'] and _fitting(row, entries):
        found, said = [], 'the project has enough for it'
    else:
        found = candidates.find(row['needs'], min(8, max(PER_LINE, row['need'])),
                                line_reports.line_words(line['text'], row['needs']['entities']), cache)
        searched = True
        if not wider and _still_short(row, line, found, entries, ctx):
            entity = row['needs']['entities'][0]
            more = candidates.find_wider(entity, line_reports.in_order(line['text'], pack_status.line_terms(line, ctx)), PER_LINE, cache)
            wider = not any(f.get('failed') for f in more)
            found += [f for f in more if f.get('failed') or f['id'] not in [c.get('id') for c in found]]
        said = '%d found' % sum(1 for f in found if f.get('id'))
        from_google = sum(1 for f in found if f.get('how') == 'Google')
        said += ' (%d with a wider Google search, rights unknown)' % from_google if from_google else ''
    return _keep(line, found, said, searched=searched, wider=wider)


def _keep(line, found, said, searched, **more):
    """Save what a search found with its line; more: which searches need not be sent again."""
    failed = [f for f in found if f.get('failed') and not f['why'].startswith(NOTHING_THERE)]
    paused = '; '.join(dict.fromkeys(f['why'] for f in failed)) or None
    kept = [f for f in found if f.get('id')]
    # with what the search tools learnt about them (whose official picture it is, its licence)
    result_store.keep([state.session.results[f['id']] for f in kept if f['id'] in state.session.results])

    def edit(saved):
        now = pack_store.line_by_id(saved, line['id'])
        if now is None or now['text'] != line['text'] or now.get('about') != line.get('about') or (
                now.get('pictures') != line.get('pictures')):
            return      # changed while it was searched: the next look takes it as it is now
        known = set(c['id'] for c in now['candidates'])
        now['candidates'] += [c for c in kept if c['id'] not in known]
        now.update(more, searched=searched and not failed, paused=paused)
    pack_store.change(edit)
    return said + (' - not finished: %s' % paused[:200] if paused else '')


def _still_short(row, line, found, entries, ctx):
    """True when fewer shots than the line needs clearly fit it: two of its words in the caption, or its only one."""
    words = pack_status.line_terms(line, ctx)
    known = [pack_status.record_of(i) for i in dict.fromkeys(
        [f['id'] for f in found if f.get('id')] + [c['id'] for c in line['candidates']])]
    known = [r for r in known if r and not privacy.record_flags(r)] + [
        pack_status.entry_of(a, entries) or {} for a in row['assigned']]
    enough = min(2, len(words))
    return sum(1 for r in known if line_reports.matched(r, words) >= enough) < row['need']


def _fitting(row, entries):
    """True when the project's files for a line show what it says, not only who it is about."""
    if row['needs']['terms']:
        return any(a in row['have']['exact'] for a in row['assigned'])
    words = line_reports.line_words(row['text'], row['needs']['entities'])
    return not words or any(line_reports.fits_words(pack_status.entry_of(a, entries) or {}, words) for a in row['assigned'])


# ------------------------------------------------------------------ saving what was chosen
def build(job=None):
    """Download the chosen shots that are not in the project, check what they show, write the pack. Returns lines."""
    from cuttings.mcp_server.tools import download    # tools import the services
    pack = pack_store.needed()
    entries = pack_status.saved_files()
    wanted = [ref for ref in dict.fromkeys(r for l in pack['lines'] for r in l['chosen'])
              if pack_status.entry_of(ref, entries) is None]
    said = []
    if wanted:
        if job is not None:
            job.progress = 'downloading %d shots' % len(wanted)
        height, _ = download._wanted_height(None)
        said = batch.download_items(list(wanted), height, config.MAX_VIDEO_MB, job)
    if job is not None and job.cancel.is_set():
        return said + ['Cancelled: the pack was not written. What was downloaded stays in the project.']
    _settle(wanted, said)
    pack = pack_store.needed()
    _check(pack, job)
    if job is not None:
        if job.cancel.is_set():
            return said + ['Cancelled: the pack was not written. What was downloaded stays in the project.']
        job.progress = 'writing the pack'
    folder, rows = pack_files.write(pack)
    counts = pack_status.counts(rows)
    return said + ['Source pack written: %s - %d ready, %d to look at, %d missing something. Open index.html.' % (
        folder, counts['ready'], counts['look'], counts['missing'])]


def _settle(wanted, said):
    """A choice saved under another id (the same picture was already there) now names that file, so it holds
    after a restart; why a choice was not saved is kept with its line."""
    entries = pack_status.saved_files()
    names, why = {}, {}
    for ref in wanted:
        entry = pack_status.entry_of(ref, entries)
        if entry is None:
            why[ref] = next((l[len(ref) + 2:] for l in said if l.startswith('%s: ' % ref)), 'not saved')
        elif entry.get('id') != ref:
            names[ref] = os.path.relpath(entry['file'], state.session.project_dir())

    def edit(pack):
        for line in pack['lines']:
            line['not_saved'] = dict((ref, why[ref]) for ref in line['chosen'] if ref in why)
            line['captions'] = dict((names.get(ref, ref), text) for ref, text in (line.get('captions') or {}).items())
            line['chosen'] = list(dict.fromkeys(names.get(ref, ref) for ref in line['chosen']))
    pack_store.change(edit)


def _check(pack, job):
    """check_assets for the chosen files not checked yet for what their line is about."""
    ctx, entries = line_reports.context(pack.get('subject')), pack_status.saved_files()
    todo, entities = {}, {}
    for line in pack['lines']:
        subjects, _ = line_reports.line_subjects(pack_store.item(line), line['text'], ctx)
        for entry in (pack_status.entry_of(ref, entries) for ref in line['chosen']):
            if entry is None or entry.get('type') not in asset_checks.CHECKED_TYPES:
                continue
            verdicts = (entry.get('evidence') or {}).get('verdicts') or {}
            missing = [e for e in subjects if e['name'] not in verdicts]
            if missing:
                todo[entry['file']] = entry
                entities.update((e['name'], e) for e in missing)
    if todo:
        # the profile's other entities too: a rival's name in the picture counts against the line's own
        entities.update((e['name'], e) for e in ctx.entities)
        asset_checks.check_assets_work(job, list(todo.values()), list(entities.values()), state.session.project)


def start(kind, work, ids, background):
    """Run work(job) as the project's one search or build: (its job, None), or (None, its lines) when not in
    the background; (None, None) when one is already running."""
    project = state.session.project
    if not claim_work(kind, project):
        return None, None

    def run(job=None):
        try:
            return work(job)
        finally:
            free_work(kind, project)
    if not background:
        return None, run()
    try:
        return jobs.start_job(ids, run, what='source_pack(action="%s")' % ('start' if kind == 'search' else 'build')), None
    except Exception:
        free_work(kind, project)
        raise
