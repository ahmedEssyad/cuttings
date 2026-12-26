"""The editor's folder (package/): everything the research found about the story, unsure items included."""

import os

from mcp.server.mcpserver.exceptions import ToolError

from cuttings.mcp_server import asset_checks, claim_sources, profiles, project_notes, reliability as health_lib, state, transcripts
from cuttings.research import asset_evidence


def write(lines=None, script=None):
    """package/story.md (the profile, the notes, the coverage of the script when given, the assets by what they show
    and how specific they are, what is still unsure), fact_sheet.md and credits.txt."""
    from cuttings.mcp_server.tools import coverage as tools_coverage, manifest, profile, stories
    folder = state.session.project_dir('package')
    parts = ['# Story package: %s' % state.session.project, '', profile.profile_text(profiles.read_profile()), '']
    notes_text = project_notes.read_notes()
    if notes_text:
        parts += ['## Notes', notes_text.strip(), '']
    said = stories.fact_sheet()
    known = claim_sources.all_claims()
    if known:
        with open(os.path.join(state.session.project_dir(), 'fact_sheet.md'), encoding='utf-8') as f:
            said = f.read()
    transcripts.write_text(os.path.join(folder, 'fact_sheet.md'), said)     # without claims: how to add them
    parts += ['## Facts', 'See fact_sheet.md (%d typed claims).' % len(known), '']
    if lines or script:
        tools_coverage.coverage(lines, script)
        with open(os.path.join(state.session.project_dir(), 'coverage-auto.md'), encoding='utf-8') as f:
            parts += ['## Coverage', f.read(), '']
    entries = asset_checks.fresh([e for e in state.session.manifest() if e.get('type') in asset_checks.CHECKED_TYPES and e.get('file')])
    by_level, unsure = {}, []
    for entry in entries:
        for name, verdict in ((entry.get('evidence') or {}).get('verdicts') or {}).items():
            if verdict.get('shows') is True:
                by_level.setdefault((name, verdict.get('specificity')), []).append(entry)
            elif verdict.get('shows') is None:
                unsure.append((name, entry))
    parts += ['## Assets (%d, %d checked)' % (len(entries), sum(1 for e in entries if (e.get('evidence') or {}).get('verdicts')))]
    for (name, level), group in sorted(by_level.items(), key=lambda kv: (kv[0][0], asset_evidence.level_rank(kv[0][1]))):
        parts.append('- %s, %s (%d): %s' % (name, level, len(group), ', '.join(
            (e.get('id') or os.path.relpath(e['file'], state.session.project_dir())) for e in group[:20])))
    if unsure:
        parts.append('- Unsure (%d): %s - look at them (tag_asset) before use' % (len(unsure), ', '.join(
            (e.get('id') or os.path.basename(e['file'])[:40]) for _, e in unsure[:20])))
    parts.append('')
    try:
        credit_text = manifest.credits('txt')
        transcripts.write_text(os.path.join(folder, 'credits.txt'), credit_text)
        parts += ['## Credits', 'See credits.txt.', '']
    except ToolError as e:
        parts += ['## Credits', str(e), '']
    if state.session.health:
        parts += ['## Tools at %s' % state.session.health[0], health_lib.short(state.session.health[1]), '']
    path = os.path.join(folder, 'story.md')
    transcripts.write_text(path, '\n'.join(parts))
    return 'Package written: %s (story.md, fact_sheet.md, credits.txt). %d assets, %d facts, %d unsure.' % (
        folder, len(entries), len(known), len(unsure))
