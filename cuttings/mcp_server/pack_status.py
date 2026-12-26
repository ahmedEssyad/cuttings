"""Whether each line of a source pack is ready, needs a look or misses something, and why, in words a client
understands. 'next' says what Claude can do about it (never shown on the client's page)."""

import os
import re

from mcp.server.mcpserver.exceptions import ToolError

from cuttings.mcp_server import (
    asset_checks, line_reports, pack_pictures, pack_store, pack_text, pacing, privacy, state)
from cuttings.media import rights, shapes, timed_words
from cuttings.research import asset_evidence, claim_checks, claim_numbers, claim_spans, line_evidence, story_angles, text_dates

READY, LOOK, MISSING = 'ready', 'look', 'missing'
LIMITED = re.compile(r'\b(?:by[- ])?(?:nc|nd)\b|non-?commercial|no[- ]?deriv', re.I)
TO_CLAUDE = re.compile(r'\s*\(claims action="add"\)')      # a hint the client's page leaves out


def saved_files():
    """Every file of the project a line can show, with only the checks that still count."""
    return asset_checks.fresh([e for e in state.session.manifest() if e.get('type') in pacing.VISUAL_TYPES and
                               e.get('file') and os.path.isfile(e['file'])])


def record_of(ref):
    """The search result called ref, or None."""
    try:
        return state.session.result(str(ref))
    except ToolError:
        return None


def entry_of(ref, entries):
    """The saved file a choice stands for: by its id, path or name, else the file its result was saved as (the
    same picture may have been in the project already, under another id)."""
    found = asset_checks.find_entry(entries, ref)
    if found is not None:
        return found
    record = record_of(ref) or {}
    if record.get('file'):
        return next((e for e in entries if e['file'] == record['file']), None)
    return next((e for e in entries if record.get('url') and not e.get('part') and e.get('type') == record.get('type') and
                 e.get('source_url') == record['url']), None)


def _problem(level, text, step=''):
    return {'level': level, 'text': text, 'next': step}


def shot_view(ref, item):
    return {'ref': str(ref), 'kind': item.get('type'), 'file': item.get('file'),
            'title': item.get('title') or item.get('page_title') or item.get('quote') or '',
            'site': item.get('outlet') or item.get('site') or item.get('channel') or '', 'author': item.get('author') or '',
            'page': item.get('page') or item.get('source_url') or item.get('url') or '',
            'date': item.get('published') or (item.get('evidence') or {}).get('date') or '',
            'rights': rights.label(item), 'rights_text': rights.text(item),
            'license': item.get('license') or item.get('license_hint') or '', 'license_url': item.get('license_url') or ''}


def _shot(ref, line, entries, about_text, subjects, ctx, article):
    """One chosen shot: shot_view with 'problems' and 'counts' (it can stand under the line)."""
    entry, why_not, wanted = entry_of(ref, entries), line.get('not_saved') or {}, line.get('pictures')
    if entry is None:
        record = record_of(ref) or {}
        why = why_not.get(str(ref))
        return dict(shot_view(ref, record), file=None, counts=False, caption=(line.get('captions') or {}).get(str(ref)) or '', problems=[_problem(
            MISSING, 'a chosen shot could not be saved' if why else 'a chosen shot is not downloaded yet',
            '%s: %s' % (ref, why) if why else '%s: source_pack(action="build") downloads it' % ref)])
    shot, problems = dict(shot_view(ref, entry), counts=True), []
    names = ', '.join(e['name'] for e in subjects)
    shot['caption'] = (line.get('captions') or {}).get(str(ref)) or ''
    if article and pack_pictures.small(entry):
        problems.append(_problem(LOOK, 'small for a published page: %d pixels wide' % entry['width'], str(ref)))
    if wanted:              # what it must show was said: its caption names that, or someone looked and picked it
        if not line.get('picked') and not pack_pictures.fit(entry, wanted):
            problems.append(_problem(LOOK, 'not confirmed that a shot shows %s' % ' or '.join(wanted),
                                     '%s: look at it, then choose it with use=[...]' % ref))
    elif entry.get('type') in asset_checks.CHECKED_TYPES:
        for severity, message in line_reports.asset_problems(ref, entry, about_text, subjects, ctx):
            if severity == 'wrong':
                shot['counts'] = False
                problems.append(_problem(MISSING, 'a chosen shot does not show %s' % names, message))
            elif severity == 'date':
                problems.append(_problem(LOOK, 'a shot is from another time than the line', message))
            elif severity == 'weak':
                problems.append(_problem(LOOK, 'a shot is only loosely about %s' % (names or 'the line'), message))
            else:
                problems.append(_problem(LOOK, 'not confirmed that a shot shows %s' % (names or 'what the line says'), message))
        model = ((entry.get('evidence') or {}).get('model') or {}).values()
        if not subjects and not any(answer.get('shows') for answer in model):
            problems.append(_problem(LOOK, 'the line names nobody listed: someone must look whether the shot fits',
                                     '%s: look at it, then tag_asset; or start again with this line\'s "about"' % ref))
    if shot['rights'] in ('permission', 'unknown'):
        problems.append(_problem(LOOK, 'official material: check the owner\'s press terms before using a shot'
                                 if entry.get('official') else 'permission is needed to use a shot'
                                 if shot['rights'] == 'permission' else 'the rights of a shot are not known', '%s: %s' % (ref, shot['license'] or 'no licence stated')))
    elif LIMITED.search('%s %s' % (entry.get('license') or '', entry.get('license_hint') or '')):
        problems.append(_problem(LOOK, 'a shot\'s licence limits commercial use or changes', '%s: %s' % (ref, shot['license'])))
    flagged = privacy.record_flags(entry) or entry.get('do_not_show')
    if flagged:
        problems.append(_problem(LOOK, 'a shot mentions someone who must not be shown', '%s: %s' % (ref, ', '.join(flagged))))
    return dict(shot, problems=problems)


def _dated(claim, written, text):
    """The number is the year of a date claim, or the day when the text gives the claim's whole date."""
    date = str(claim.get('value'))
    return claim.get('unit') == 'date' and (date[:4] == written or (
        date[8:10].lstrip('0') == written and any(d['date'] == date for d in text_dates.dates_in(text))))


def _numbers(text, subjects, ctx, differing):
    """(problems, the claims behind the line's figures)."""
    used, problems = [], []
    for severity, message in claim_checks.check_text(text, ctx.known, [e['name'] for e in subjects], used):
        if severity == 'unsourced':
            problems.append(_problem(MISSING, 'no source for %s' % message.split(': ')[0], message))
        elif severity in ('wrong', 'other'):
            problems.append(_problem(MISSING, 'a figure does not match its source: %s' % TO_CLAUDE.sub('', message), message))
        elif severity != 'ok':
            problems.append(_problem(LOOK, message, message))
    for written in claim_numbers.left_out(
            text, [n for e in subjects for n in [e['name']] + list(e.get('aliases') or [])]):     # "in 1968", "15 titles"
        claim = next((c for c in ctx.known if claim_checks.is_about(c, [e['name'] for e in subjects]) and
                      (str(c.get('value')) in (written, written + '.0') or str(c.get('written') or '') == written or
                       _dated(c, written, text))), None)
        if claim is not None:
            used += [claim] if all(claim is not other for other in used) else []      # a date's year and day: once
        elif not any(written in span for _, _, span in claim_spans.spans(text)):      # "since 1974" was checked above
            problems.append(_problem(LOOK, 'no source confirms the number %s' % written,
                                     'a date or a count: check it, then claims(action="add")'))
    for claim in used:
        if story_angles.one_source(claim):
            problems.append(_problem(LOOK, 'only one source gives %s' % claim_checks.show(claim)))
        if any(claim is other for same in differing for other in same):
            problems.append(_problem(LOOK, 'sources differ on %s' % claim_checks.show(claim), 'fact_sheet() lists them'))
    return problems, [{'value': claim_checks.show(c), 'entity': c.get('entity') or '',
                       'meaning': (c.get('what') or c.get('metric') if c.get('definition') == 'value' else c.get('definition')) or '',
                       'as_of': str(c.get('as_of') or ''), 'source': c.get('source') or '', 'url': c.get('source_url') or ''}
                      for c in used]


def _line(number, line, entries, ctx, differing, article):
    item = pack_store.item(line)
    subjects, about_text = line_reports.line_subjects(item, line['text'], ctx)
    shots = [_shot(ref, line, entries, about_text, subjects, ctx, article) for ref in line['chosen']]
    need = pacing.line_shots(item, ctx.settings)
    good = len(set(s['file'] for s in shots if s['counts']))
    problems = [p for shot in shots for p in shot['problems']]
    if good < need:
        problems.insert(0, _problem(MISSING, 'has %d of the %d shot%s it needs' % (good, need, '' if need == 1 else 's')))
    if not subjects and not shots and not line.get('pictures'):
        problems.append(_problem(LOOK, 'it is not clear who or what the line is about, so nothing was searched for it',
                                 'start again with this line\'s "about", or choose its shots with use=[...]'))
    terms = line_evidence.distinctive_terms(line['text'], ctx.entities)
    shown = [entry_of(s['ref'], entries) for s in shots if s['counts']]
    if line.get('pictures'):
        pass                                # each shot was held against them
    elif terms and shown and not any(line_reports.names_a_term(e, terms) for e in shown):
        problems.append(_problem(LOOK, 'no shot is known to show %s' % ', '.join(terms[:3])))
    elif shown and not line.get('picked') and not any(
            line_reports.fits_words(e, line_reports.line_words(line['text'], subjects)) for e in shown):
        problems.append(_problem(LOOK, 'the shots show %s in general: confirm that they fit the line' % (
            ', '.join(e['name'] for e in subjects) or 'the subject'), 'look at them, then choose with use=[...]'))
    claims = []
    for paragraph in line['text'].split('\n'):          # a section's paragraphs are each about their own
        theirs, used = _numbers(paragraph, line_reports.line_subjects(item, paragraph, ctx)[0], ctx, differing)
        problems += [p for p in theirs if p not in problems]
        claims += [c for c in used if c not in claims]
    levels = [p['level'] for p in problems]
    return {'number': number, 'id': line['id'], 'text': line['text'], 'title': line.get('title') or '',
            'pictures': line.get('pictures') or [], 'about': [e['name'] for e in subjects], 'need': need,
            'status': MISSING if MISSING in levels else LOOK if LOOK in levels else READY,
            'shots': shots, 'problems': problems, 'claims': claims, 'paused': line.get('paused')}


def report(pack):
    """Every line of the pack: _line's fields with 'suggested' (files of the project, then results found, up
    to the shots it still needs) and 'candidates' (every result found for it)."""
    ctx, entries = line_reports.context(pack.get('subject')), saved_files()
    differing = [same for _, same in story_angles.disagreements(ctx.known)]
    article = pack.get('kind') == pack_text.ARTICLE
    rows = [_line(n, line, entries, ctx, differing, article) for n, line in enumerate(pack['lines'], 1)]
    _repeats(rows)
    taken = taken_by([shot['ref'] for row in rows for shot in row['shots']], entries)
    photos = [s['file'] for row in rows for s in row['shots'] if s['file']]
    for row, line in zip(rows, pack['lines']):
        found, words, wanted = [], line_terms(line, ctx), line.get('pictures')
        for candidate in line['candidates']:
            record = record_of(candidate['id'])
            if record and not privacy.record_flags(record):
                thing = pack_pictures.fit(record, wanted) if wanted else None
                found.append(dict(shot_view(candidate['id'], record), how=candidate['how'], thing=thing,
                                  fits=int(bool(thing)) if wanted else line_reports.matched(record, words),
                                  general=not wanted and (candidate['how'] == 'official' or bool(
                                      asset_evidence.found_in(asset_evidence.metadata_text(record), ctx.entities))),
                                  small=article and pack_pictures.small(record),
                                  thumbnail=record.get('thumbnail'),
                                  address=record.get('url'), fills=shapes.orientation(record.get('width'), record.get('height')) == 'landscape'
                                  if article else bool(ctx.tall and shapes.fills(record, ctx.tall))))
        # the most of the line's words first, then (a tall cut) what fills the frame; official sites, Commons,
        # then Google when they are equal
        found.sort(key=lambda c: (-c['fits'], c['small'], not c['fills'], c['how'] == 'Google'))
        row['candidates'], row['suggested'] = found, []
        if row['shots']:
            continue
        by_ref = dict((c['ref'], c) for c in found)
        for ref in dict.fromkeys(_order(row, line, found, words, entries, ctx, taken)):
            address = (by_ref.get(ref) or {}).get('address') or ref
            if len(row['suggested']) >= row['need']:
                break
            if ref in taken or address in taken:
                continue
            photo = (by_ref.get(ref) or {}).get('thumbnail') or (entry_of(ref, entries) or {}).get('file')
            if not any(pack_pictures.same_photo(photo, other) for other in photos):
                row['suggested'].append(ref)
                photos.append(photo)
                taken |= {ref, address}
    return rows


def _order(row, line, found, words, entries, ctx, taken):
    """What can be suggested for a line, the best first. Nothing that neither fits it nor shows its subject."""
    wanted = line.get('pictures')
    if wanted:
        things = dict((c['ref'], c['thing']) for c in found if c['thing'])
        ours = dict((str(e.get('id') or e['file']), pack_pictures.fit(e, wanted)) for e in entries)
        ours = dict((ref, thing) for ref, thing in ours.items() if thing)
        return pack_pictures.in_turns(list(ours) + list(things), dict(things, **ours))
    ready = line_reports.coverage_row(row['number'], pack_store.item(line), ctx, set(taken))['assigned']
    fitting = [ref for ref in ready if line_reports.fits_words(entry_of(ref, entries) or {}, words)]
    # what fits the line first (the project's files, then results), then what only shows its subject
    return fitting + [c['ref'] for c in found if c['fits']] + ready + [c['ref'] for c in found if c['general']]


def taken_by(refs, entries):
    """Every name the chosen shots go by (id, file, address): no other line is offered them."""
    names = set()
    for ref in refs:
        entry, record = entry_of(ref, entries) or {}, record_of(ref) or {}
        names |= {str(ref), entry.get('id'), entry.get('file'), entry.get('source_url'), record.get('url')}
    return names - {None, ''}


def line_terms(line, ctx):
    """What a line's shot should show besides who it is about: its words and its own names ("Arc")."""
    names = [w for t in line_evidence.distinctive_terms(line['text'], ctx.entities) for w in timed_words.fold(t).split()]
    return list(dict.fromkeys(line_reports.line_words(line['text'], ctx.entities) + [w for w in names if len(w) > 2]))


def _repeats(rows):
    """One picture under several lines: said on each line after the first."""
    first = {}
    for row in rows:
        for path in dict.fromkeys(s['file'] for s in row['shots'] if s['counts']):
            if path in first:
                row['problems'].append(_problem(LOOK, 'the same shot is used for line %d' % first[path]))
                row['status'] = LOOK if row['status'] == READY else row['status']
            first.setdefault(path, row['number'])


def counts(rows):
    return dict((level, sum(1 for r in rows if r['status'] == level)) for level in (READY, LOOK, MISSING))
