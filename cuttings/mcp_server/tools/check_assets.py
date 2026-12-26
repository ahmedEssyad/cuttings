"""check_assets, tag_asset."""

import datetime
import os
import shutil
import tempfile

from mcp.server.mcpserver import Image
from mcp.server.mcpserver.exceptions import ToolError

from cuttings.mcp_server import (
    app, asset_checks, config, imaging, jobs, profiles, project_videos, sandbox, state)
from cuttings.research import asset_evidence


@app.server.tool(structured_output=False)
def check_assets(files: list[str] | None = None, entity: str | None = None, background: bool | None = None) -> list:
    """What each asset shows and how specific it is, for the profile's entities (or entity): read from the
    text inside the picture (the Mac's text reader; for videos, 4 frames), a match with the entity's logo
    (get_logo first), the title/caption/address it came with (never the search words) and whether it is
    from the entity's own site. Each asset gets per entity: shows yes/no/?, a specificity (exact: the event
    or product; specific: the company; related: only named around it; generic: stock or nothing ties it)
    and its date, stored in the manifest. files: ids or paths (default: every picture, video and clip).
    Unsure ones are shown below: look at them and record the answer with tag_asset. Many assets run as a
    background job (job_status)."""
    entities = profiles.project_entities(entity)
    if not entities:
        raise ToolError('No entities to check for: profile(action="add_entity", name="Intel") first, or pass entity.')
    entries, unknown = asset_checks.asset_entries(files)
    if not entries:
        raise ToolError('No pictures, videos or clips to check%s.' % (' (unknown: %s)' % ', '.join(unknown) if unknown else ''))
    if background or (background is None and len(entries) > 25):
        job = jobs.start_job([e.get('id') or e['file'] for e in entries], lambda job, *a: asset_checks.check_assets_work(job, *a),
                         entries, entities, state.session.project, what='check_assets (%d assets)' % len(entries))
        return ['Checking %d assets in the background as %s (about %d s): job_status(%r) gives the table.'
                % (len(entries), job.id, 2 + len(entries), job.id)]
    lines = asset_checks.check_assets_work(None, entries, entities, state.session.project)
    if unknown:
        lines.append('Unknown: %s' % ', '.join(unknown))
    return _with_unsure_sheet(lines, entities, files={e['file'] for e in entries})


def _with_unsure_sheet(lines, entities, project=None, files=None):
    """The lines, plus a contact sheet of the assets of this run (files) nothing could decide on."""
    unsure = []
    for entry in state.session.manifest(project):
        if files is not None and entry.get('file') not in files:
            continue
        verdicts = (entry.get('evidence') or {}).get('verdicts') or {}
        if any(verdicts.get(e['name'], {}).get('confidence') == 'unsure' for e in entities) and \
                entry.get('type') in asset_checks.CHECKED_TYPES and os.path.isfile(entry.get('file') or ''):
            unsure.append(entry)
    if not unsure:
        return ['\n'.join(lines)]
    tiles = []
    for entry in unsure[:config.SHEET_SIZE]:
        try:
            if entry['type'] == 'image':
                with imaging.open_image(entry['file']) as picture:
                    picture.draft('RGB', (config.TILE_WIDTH * 2, config.TILE_HEIGHT * 2))
                    tiles.append((entry.get('id') or os.path.basename(entry['file'])[:24], picture.convert('RGB')))
            else:
                duration, _ = sandbox.probe_video(entry['file'])
                folder = tempfile.mkdtemp(dir=state.session.project_dir('.cache'))
                grabbed = project_videos.grab_frames(entry['file'], [duration / 2], folder)
                shutil.rmtree(folder, ignore_errors=True)
                if grabbed:
                    tiles.append((os.path.basename(entry['file'])[:24], grabbed[0][1]))
        except Exception:
            continue
    lines.append('\nUnsure (%d): nothing in the picture confirms or rules out the entity - look at the sheet and '
                 'answer with tag_asset(file, entity, shows=True/False, specificity=..., note="what it shows").'
                 % len(unsure))
    return ['\n'.join(lines)] + ([Image(data=imaging.contact_sheet(tiles), format='jpeg')] if tiles else [])


@app.server.tool(structured_output=False)
def tag_asset(file: str, entity: str, shows: bool, specificity: str | None = None, note: str | None = None) -> str:
    """Record what you (Claude) see in an asset, after looking at it (view, or the sheet from check_assets):
    shows: whether it shows the entity (e.g. False for another brand's graphics card under a line about
    Intel); specificity: exact | specific | related | generic; note: what it shows, in a few words. This
    answer wins over the automatic checks."""
    if specificity is not None and specificity not in asset_evidence.LEVELS:
        raise ToolError('specificity is exact, specific, related or generic.')
    entries = [e for e in state.session.manifest() if e.get('type') in asset_checks.CHECKED_TYPES and e.get('file')]
    found = asset_checks.find_entry(entries, file)
    if found is None:
        raise ToolError('No picture, video or clip %r in the manifest of project %s.' % (file, state.session.project))
    name = profiles.project_entities(entity)[0]['name']
    answer = {'shows': bool(shows), 'specificity': specificity or ('specific' if shows else 'generic'),
              'note': (note or '')[:200], 'at': datetime.datetime.now().isoformat(timespec='seconds')}

    def record(all_entries):
        for entry in all_entries:
            if entry.get('file') == found['file']:
                ev = dict(entry.get('evidence') or {})
                ev['model'] = dict(ev.get('model') or {}, **{name: answer})
                verdicts = dict(ev.get('verdicts') or {})
                verdicts[name] = {'entity': name, 'shows': answer['shows'], 'specificity': answer['specificity'],
                                  'confidence': 'sure', 'reasons': ['Claude looked: %s' % (answer['note'] or
                                                                                           ('shows it' if shows else "doesn't show it"))],
                                  'others': []}
                ev['verdicts'] = verdicts
                entry['evidence'] = ev
        return all_entries

    state.session.change_manifest(record)
    return 'Recorded for %s: %s %s %s (%s).' % (os.path.basename(found['file']), 'shows' if shows else 'does not show',
                                                name, answer['specificity'], answer['note'] or '-')
