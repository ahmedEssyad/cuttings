"""coverage: what each script line lacks, and candidates for it."""

import os

from cuttings.mcp_server import (
    app, asset_checks, candidates, claim_sources, jobs, line_reports, pacing, profiles, state, transcripts)
from cuttings.media import shapes
from cuttings.research import story_coverage


@app.server.tool(structured_output=False)
def coverage(lines: list[dict] | None = None, script: str | None = None, subject: str | None = None,
             find: bool = False, per_line: int = 4, background: bool = True) -> str:
    """What each script line needs against what the project has. Per line: what it is about (the entities it
    names; a line that refers back with "it"/"the company" is about subject or the profile's entity; a line
    naming none is about nothing listed - "about" in a line overrides), how many shots its length needs
    ("shots" in a line overrides; profile words_per_second / shot_seconds), and which checked assets fit it at
    the wanted specificity - assigned along the script without reusing one (exact ones, naming the line's
    product or event, first). A line is ok only with enough of them; numbers are checked against typed
    claims. Saved as coverage-auto.md (a hand-written coverage.md is kept).
    find=True looks for material for the lines that lack it: searches the entity's official sites and Wikimedia
    Commons (free licences) with the line's own product or event names, and lists candidate ids per line (nothing
    is downloaded: look, download the right ones, check_assets). Numbers without a source are listed to source.
    Aims for the edit's pace (profile shots_per_minute, e.g. 75 for a picture every 0.8 s): says how many shots the
    script needs against the project's pictures and clips, asks for as many candidates as each line is short
    (per_line at least), and names the long videos to cut 1-2 s pieces from (harvest_moments short=..., cut=True).
    It runs as a background job by default (several searches per line)."""
    items = line_reports.items_of(lines, script)
    if find:
        return _find(items, subject, min(max(1, per_line), 8), background)
    ctx = line_reports.context(subject)
    entries, tall = ctx.entries, ctx.tall
    checked = sum(1 for e in entries if (e.get('evidence') or {}).get('verdicts'))
    older = sum(1 for e in state.session.manifest() if e.get('type') in asset_checks.CHECKED_TYPES and (e.get('evidence') or {}).get('verdicts')
                and (e.get('evidence') or {}).get('version') != asset_checks.EVIDENCE_VERSION)
    out = ['# Coverage (automatic): %s\n' % state.session.project,
           'Wants %s evidence or better. %d assets, %d checked%s%s.\n' % (
               ctx.want, len(entries), checked,
               '; %d checked with an older version of check_assets, which judges differently now: run check_assets '
               'again' % older if older else '',
               ' - check_assets the other %d before trusting this' % (len(entries) - checked - older)
               if checked + older < len(entries) else ''),
           '| # | Line | Shots | Assigned | Gaps |', '|---|---|---|---|---|']
    used, gaps_total, short, filling = set(), 0, 0, [0, 0]
    for number, item in enumerate(items, 1):
        row = line_reports.coverage_row(number, item, ctx, used)
        gaps_total += len(row['gaps'])
        short += max(0, row['need'] - len(row['assigned']))
        fit = ''
        if row['fills'] is not None:
            filling[0], filling[1] = filling[0] + row['fills'], filling[1] + len(row['assigned'])
            fit = ' [%d of %d fill %s]' % (row['fills'], len(row['assigned']), tall)
        out.append('| %d | %s (about: %s) | %d | %s%s | %s |' % (
            number, row['text'].replace('|', '/')[:80], row['names'], row['need'],
            ', '.join(row['assigned'][:6]) or '-', fit,
            '; '.join(g.replace('|', '/')[:160] for g in row['gaps']) or 'ok'))
    pace, _, _ = pacing.pace_report(items, ctx.settings)
    out += [''] + pace
    if tall and filling[1]:
        out.append('Tall frame (%s): %d of the %d assigned assets fill it; the others would be shown whole over a '
                   'blurred copy (a picture fills when at least half of it is kept, a clip when its subject stays '
                   'in the crop, a page when it has a phone capture).' % (tall, filling[0], filling[1]))
    path = os.path.join(state.session.project_dir(), 'coverage-auto.md')
    transcripts.write_text(path, '\n'.join(out) + '\n')
    return '\n'.join(out[1:]) + '\n\n%d gaps in %d lines, %d shots short. Saved: %s. coverage(..., find=True) looks for material.' % (
        gaps_total, len(items), short, path)


def _find_work(job, items, subject, per_line):
    entities = profiles.project_entities(project=job.project if job else None)
    main = profiles.project_entities(subject)[0] if subject else (entities[0] if len(entities) == 1 else None)
    want = profiles.read_profile().get('want', 'specific')
    known = claim_sources.all_claims()
    entries = asset_checks.fresh([e for e in state.session.manifest() if e.get('type') in asset_checks.CHECKED_TYPES and e.get('file')])
    settings = profiles.read_profile()
    pace, need_all, have_all = pacing.pace_report(items, settings)
    out, used = list(pace), set()
    tall = profiles.shapes_wanted(settings)[0] if profiles.tall_project(settings) else None
    for number, item in enumerate(items, 1):
        if job is not None:
            if job.cancel.is_set():
                break
            job.progress = 'line %d of %d' % (number, len(items))
        text = str(item.get('text') or '').strip()
        need = pacing.line_shots(item, settings)
        result = story_coverage.coverage_line(text, entities, main, entries, known, want, used, need, item.get('about'))
        if not result['gaps']:
            out.append('%d. %s - covered' % (number, text[:80]))
            continue
        # aim for the pace: as many candidates as the line is short of shots (at most 8 per search)
        per_line = min(8, max(per_line, need - len(result['assigned'])))
        found = ['(%s: %s)' % (f['failed'], f['why'][:80]) if f.get('failed') else '%s (%s)' % (f['id'], f['how'])
                 for f in candidates.find(result['needs'], per_line)]
        numbers = [g for g in result['gaps'] if 'claim' in g or 'source' in g]
        if tall:      # candidates that fill the tall frame first, and how many do
            ids = [f.split()[0] for f in found if not f.startswith('(')]
            full = [i for i in ids if shapes.fills(state.session.results.get(i) or {}, tall)]
            found = sorted(found, key=lambda f: f.split()[0] not in full)
            if ids:
                found.append('[%d of %d fill %s]' % (len(full), len(ids), tall))
        out.append('%d. %s\n   gaps: %s\n   candidates: %s%s' % (
            number, text[:80], '; '.join(g[:120] for g in result['gaps']), ', '.join(found) or 'none found',
            '\n   numbers: add their source (claims add, or a sourced line in the notes), or data_pack' if numbers else ''))
    out.append('Next: download the candidates you want, check_assets, then coverage again.')
    return out


def _find(items, subject, per_line, background):
    if background:
        job = jobs.start_job(['line %d' % (i + 1) for i in range(len(items))],
                             lambda job, *a: _find_work(job, *a), items, subject, per_line,
                             what='coverage (find=True, %d lines, background=True)' % len(items))
        return 'Looking for material for %d lines in the background as %s: job_status(%r) lists the candidates per line.' % (
            len(items), job.id, job.id)
    return '\n'.join(_find_work(None, items, subject, per_line))
