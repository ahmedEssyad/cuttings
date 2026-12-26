"""Checking assets against the lines they illustrate."""

import datetime
import os
import re
import shutil
import tempfile

from mcp.server.mcpserver.exceptions import ToolError

from cuttings.mcp_server import (
    failures, imaging, profiles, project_videos, safety, sandbox, state)
from cuttings.media import broadcast, mentions, timed_words
from cuttings.research import asset_evidence, line_evidence, logo_match, ocr


# ------------------------------------------------------------------ what each asset shows
CHECKED_TYPES = ('image', 'video', 'clip')
EVIDENCE_VERSION = 3   # raised when check_assets judges differently: older verdicts count as not checked


def fresh(entries):
    """Entries with only verdicts of the current check_assets, plus Claude's own answers (tag_asset), which
    always stand. Older verdicts are dropped, so they count as not checked."""
    out = []
    for entry in entries:
        ev = entry.get('evidence') or {}
        if ev.get('version') == EVIDENCE_VERSION or not ev.get('verdicts'):
            out.append(entry)
            continue
        model = ev.get('model') or {}
        kept = {name: v for name, v in (ev.get('verdicts') or {}).items() if name in model}
        out.append(dict(entry, evidence=dict(ev, verdicts=kept)))
    return out


CHECK_FRAMES = (0.1, 0.35, 0.6, 0.85)   # where in a video its frames are read
CHECK_SIDE = 2400                         # pictures are read at most this large


def logo_for(entity, project=None):
    """The entity's logo file in the project (from get_logo), or None."""
    for entry in state.session.manifest(project):
        if entry.get('type') != 'logo' or not entry.get('file') or not os.path.isfile(entry['file']):
            continue
        if (entity.get('wikidata') and entry.get('wikidata') == entity['wikidata']) or \
                asset_evidence.found_in(entry.get('title') or '', [entity]):
            return entry['file']
    return None


def asset_entries(files, project=None):
    """Manifest entries to check: all pictures, videos and clips, or the ones named (id, path or file name)."""
    entries = [e for e in state.session.manifest(project) if e.get('type') in CHECKED_TYPES and e.get('file')]
    if not files:
        return entries, []
    chosen, unknown = [], []
    for ref in files:
        found = find_entry(entries, ref)
        if found is None:
            unknown.append(ref)
        elif found not in chosen:
            chosen.append(found)
    return chosen, unknown


def find_entry(entries, ref):
    ref = str(ref).strip()
    for entry in entries:
        if entry.get('id') == ref:
            return entry
    try:
        path = safety.project_file(ref)
    except ToolError:
        path = None
    for entry in entries:
        if path and os.path.realpath(entry['file']) == path:
            return entry
    named = [e for e in entries if os.path.basename(e['file']) == ref or
             os.path.basename(e['file']).startswith(ref.rstrip('.') + '.')]
    if not named and re.match(r'^clip\s*\d+$', ref, re.I):  # "clip 10" in a coverage table
        number = re.findall(r'\d+', ref)[0]
        named = [e for e in entries if e.get('type') == 'clip' and os.path.basename(e['file']).startswith(number + '.')]
    return named[0] if len(named) == 1 else None


def _pictures_of(entry, work):
    """The pictures to read for an asset: the picture itself (a smaller copy when it is huge: some originals
    are 150 megapixels), or a few frames of a video."""
    if entry.get('type') == 'image':
        try:
            with imaging.open_image(entry['file']) as picture:
                if max(picture.size) <= CHECK_SIDE:
                    return [entry['file']]
                picture.draft('RGB', (CHECK_SIDE, CHECK_SIDE))
                small = picture.convert('RGB')
                small.thumbnail((CHECK_SIDE, CHECK_SIDE))
                path = os.path.join(work, 'small.jpg')
                small.save(path, 'JPEG', quality=92)
                return [path]
        except Exception:
            return [entry['file']]
    try:
        duration, _ = sandbox.probe_video(entry['file'])
        project_videos.grab_frames(entry['file'], [duration * f for f in CHECK_FRAMES], work)
    except Exception:
        return []
    return sorted(os.path.join(work, n) for n in os.listdir(work) if n.lower().endswith('.jpg'))


def _verdicts(entry, entities, read, logos, exact_terms):
    """{entity: judge()} for one asset from its pictures' text, logo matches, metadata and source."""
    pictures = read['pictures']
    text = ' \n '.join(ocr.picture_words(read['text'].get(p)) for p in pictures)
    meta = asset_evidence.metadata_text(entry)
    logo = {}
    for entity in entities:
        features = logos.get(entity['name'])
        if features:
            logo[entity['name']] = max([logo_match.logo_inliers(p, features) for p in pictures] or [0])
    describes = entry.get('type') == 'image' and (entry.get('site') == 'Wikimedia Commons' or bool(entry.get('official')))
    marks, clear = {}, set()
    for picture in pictures:
        for line in read['text'].get(picture) or []:
            for mark, count in asset_evidence.other_marks(line.get('text'), entities).items():
                marks[mark] = marks.get(mark, 0) + count
                if (line.get('confidence') or 0) >= 0.8:
                    clear.add(mark)
    clear |= {m for m, n in marks.items() if n >= 2}
    for picture in pictures:  # read once but clearly a name: ThinkPad (an inner capital), SAMSUNG (5+ capitals)
        for line in read['text'].get(picture) or []:
            for mark in asset_evidence.other_marks(line.get('text'), entities):
                token = next((t for t in re.findall(r'[A-Za-z][A-Za-z0-9\-]+', line.get('text') or '') if t.upper() == mark), '')
                if re.search(r'[a-z][A-Z]', token) or (len(mark) >= 5 and (line.get('confidence') or 0) >= 0.5):
                    clear.add(mark)
    signals = {'metadata': asset_evidence.found_in(meta, entities), 'picture_text': asset_evidence.found_in_picture(text, entities),
               'marks': marks, 'clear_marks': sorted(clear), 'describes': describes,
               'logo': {k: v for k, v in logo.items() if v >= logo_match.MIN_LOGO_INLIERS},
               'official': [e['name'] for e in entities if asset_evidence.on_domain(entry.get('page') or entry.get('source_url'),
                                                                               e.get('domains'))
                            or entry.get('official') == e['name'] or asset_evidence.own_channel(entry, e)],
               'stock': asset_evidence.is_stock(entry),
               'exact_terms': [t for t in exact_terms if timed_words.fold(t) and
                               timed_words.fold(t) in timed_words.fold(text + ' ' + meta)],
               'products': {e['name']: [p for p in e.get('products') or []
                                        if mentions.mentions(meta, [{'name': p, 'aliases': []}])] for e in entities},
               'model': (entry.get('evidence') or {}).get('model') or {}}
    verdicts = {e['name']: asset_evidence.judge(e, entities, signals) for e in entities}
    return verdicts, text, logo


def check_assets_work(job, entries, entities, project):
    """Reads every asset (text in the pictures, logos) and records the verdicts in the manifest."""
    exact_terms = profiles.read_profile(project).get('exact_terms') or []
    logos, notes = {}, []
    for entity in entities:
        logo = logo_for(entity, project)
        if logo:
            try:
                logos[entity['name']] = logo_match.logo_features(logo)
            except Exception as e:
                notes.append('logo of %s unreadable: %s' % (entity['name'], failures.plain_error(e)))
        else:
            notes.append('no logo of %s in the project (get_logo %r adds one; the logo check is skipped)'
                         % (entity['name'], entity['name']))
    work_root = tempfile.mkdtemp(prefix='check-', dir=state.session.project_dir('.cache', project))
    try:
        if job is not None:
            job.progress = 'taking frames of videos'
        pictures = {}
        for index, entry in enumerate(entries):
            folder = os.path.join(work_root, str(index))
            os.makedirs(folder)
            pictures[entry['file']] = _pictures_of(entry, folder)
        every = [p for ps in pictures.values() for p in ps]
        if job is not None:
            job.progress = 'reading the text in %d pictures' % len(every)
        read_text = {}
        try:
            binary = ocr.ocr_binary()
            chunks = [every[i::4] for i in range(4)]
            with state.ProjectPool(max_workers=4) as pool:
                for part in pool.map(lambda chunk: ocr.read_text(chunk, binary), [c for c in chunks if c]):
                    read_text.update(part)
        except Exception as e:
            notes.append('text in pictures not read: %s' % failures.plain_error(e))
        if job is not None:
            job.progress = 'matching logos and judging %d assets' % len(entries)
        results = {}

        def judge(entry):
            verdicts, text, logo = _verdicts(entry, entities, {'pictures': pictures[entry['file']], 'text': read_text},
                                             logos, exact_terms)
            known = {'verdicts': verdicts, 'model': (entry.get('evidence') or {}).get('model')}
            return entry['file'], (line_evidence.with_picture_search(known, entry.get('picture_search'))['verdicts'],
                                   text, logo)

        with state.ProjectPool(max_workers=4) as pool:
            for file, (verdicts, text, logo) in pool.map(judge, entries):
                results[file] = (verdicts, text, logo)
    finally:
        shutil.rmtree(work_root, ignore_errors=True)
    checked_at = datetime.datetime.now().isoformat(timespec='seconds')

    def record(all_entries):
        for entry in all_entries:
            if entry.get('file') in results:
                verdicts, text, logo = results[entry['file']]
                found = dict(entry.get('evidence') or {})
                found.update({'checked': checked_at, 'version': EVIDENCE_VERSION, 'picture_text': text[:1500],
                              'logo_points': logo,
                              'verdicts': dict(found.get('verdicts') or {}, **verdicts)})
                date, how = line_evidence.asset_date(entry, entry['file'])
                found['date'], found['date_source'] = date, how
                entry['evidence'] = line_evidence.with_picture_search(found, entry.get('picture_search'))
                if entry.get('type') == 'image' and read_text:
                    # text laid over the picture (a watermark, a corner logo, a caption strip): may be cut first
                    entry['overlays'] = broadcast.picture_overlays(
                        read_text.get((pictures.get(entry['file']) or [None])[0])) or None
        return all_entries

    state.session.change_manifest(record, project)
    return _assets_report(entries, results, entities, notes)


def _assets_report(entries, results, entities, notes):
    lines = ['%d assets checked for %s%s' % (len(entries), ', '.join(e['name'] for e in entities),
                                             ' (' + '; '.join(notes) + ')' if notes else '')]
    counts = {}
    for entry in entries:
        verdicts, text, _ = results[entry['file']]
        cells = []
        for name, v in verdicts.items():
            counts[(name, v['specificity'], v['confidence'])] = counts.get((name, v['specificity'], v['confidence']), 0) + 1
            cells.append('%s: %s%s%s' % (name, {True: 'yes', False: 'NO', None: '?'}[v['shows']], ', ' + v['specificity'],
                                         '' if v['confidence'] == 'sure' else ' (%s)' % v['confidence']))
        words = re.sub(r'\s+', ' ', text).strip()
        lines.append('%s  [%s]  %s%s' % (entry.get('id') or os.path.basename(entry['file'])[:60], '; '.join(cells),
                                         '; '.join(sorted(set(r for v in verdicts.values() for r in v['reasons'])))[:220],
                                         ('  | text in it: "%s"' % words[:90]) if words else ''))
    return lines
