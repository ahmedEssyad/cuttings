"""Writing the source pack: the folder a client opens (source-pack/, everything it shows is inside it), and
the page the shots are chosen on (source_pack.html, next to the project's own files)."""

import csv
import datetime
import json
import os
import re
import shutil

from cuttings.browser import shared_files
from cuttings.mcp_server import app, claim_sources, pack_html, pack_status, pack_text, profiles, state, transcripts
from cuttings.media import credit_lines
from cuttings.research import story_angles

FOLDER, MEDIA, CHOICES = 'source-pack', 'media', 'source_pack.html'
COLUMNS = ('line', 'script', 'kind', 'file', 'what', 'author', 'site', 'address', 'date', 'rights', 'licence', 'to do', 'caption')


def _facts(pack, rows):
    subject = pack.get('subject') or ', '.join(e.get('name') or '' for e in profiles.project_entities()) or state.session.project
    return {'subject': pack.get('title') or subject, 'kind': pack.get('kind') or pack_text.SCRIPT, 'language': profiles.read_profile().get('language') or '',
            'made': datetime.date.today().isoformat(), 'counts': pack_status.counts(rows), 'lines': rows}


def write_choices(pack):
    """(path of the page the shots are chosen on, its lines)."""
    rows, base = pack_status.report(pack), state.session.project_dir()

    def shown(path):
        return os.path.relpath(path, base) if path and os.path.isfile(path) else None
    entries = pack_status.saved_files()
    for row in rows:
        for shot in row['shots']:
            shot['shown'] = shown(shot['file'])
        for candidate in row['candidates']:
            candidate['shown'] = shown(candidate['thumbnail'])
        listed = set(c['ref'] for c in row['candidates'])
        for ref in row['suggested']:         # files of the project that fit, before the results found
            entry = None if ref in listed else pack_status.entry_of(ref, entries)
            if entry is not None:
                row['candidates'].insert(0, dict(pack_status.shot_view(ref, entry), how='already in the project',
                                                 shown=shown(entry['file'])))
    path = os.path.join(base, CHOICES)
    transcripts.write_text(path, pack_html.render(_facts(pack, rows), choosing=True))
    return path, rows


def _name(number, position, shot):
    """'03-1-Intel headquarters.jpg': the line, the shot's place in it, what it is."""
    stem, ending = os.path.splitext(os.path.basename(shot['file']))
    # its title; a file without one is named after the project's own file (without its number)
    stem = re.sub(r'\.(?:jpe?g|png|webp|gif|tiff?|svg)$', '', shot['title'], flags=re.I) or re.sub(r'^\d+\.\s*', '', stem)
    stem = state.session.images.sanitize_filename(stem).encode('utf-8')[:80].decode('utf-8', 'ignore').strip(' .') or 'shot'
    return '%02d-%d-%s%s' % (number, position, stem, ending.lower())


def _copy(source, target):
    """A copy of a project file (the original stays), skipped when the pack already holds it."""
    try:
        there, now = os.stat(target), os.stat(source)
        if there.st_size == now.st_size and abs(there.st_mtime_ns - now.st_mtime_ns) < 1000:
            return
    except OSError:
        pass
    temp = target + '.part'
    shutil.copy2(source, temp)
    os.replace(temp, target)


def _cell(value):
    """A CSV cell that a spreadsheet shows as text: web text starting like a formula must not run."""
    text = re.sub(r'\s+', ' ', str(value if value is not None else '')).strip()
    return "'" + text if text[:1] in ('=', '+', '-', '@') else text


def _sources(rows, path):
    with open(path + '.part', 'w', encoding='utf-8-sig', newline='') as f:      # the mark lets Excel read Arabic
        writer = csv.writer(f)
        writer.writerow(COLUMNS)
        for row in rows:
            for shot in row['shots']:
                writer.writerow([_cell(v) for v in (
                    row['number'], row['text'], 'shot', shot['media'] or 'NOT IN THE PACK', shot['title'], shot['author'],
                    shot['site'], shot['page'], shot['date'], shot['rights_text'], shot['license'],
                    '; '.join(p['text'] for p in shot['problems']), shot['caption'])])
            for claim in row['claims']:
                writer.writerow([_cell(v) for v in (
                    row['number'], row['text'], 'figure', '', '%s = %s %s' % (claim['value'], claim['entity'], claim['meaning']),
                    '', claim['source'], claim['url'], claim['as_of'], '', '', '', '')])
    os.replace(path + '.part', path)


def _public(facts):
    """pack.json, for an editor: what the page shows as fields, with no path of this computer and no note to
    Claude."""
    def problems(found):
        return [{'level': p['level'], 'text': p['text']} for p in found]
    lines = []
    for row in facts['lines']:
        lines.append(dict((k, row[k]) for k in ('number', 'title', 'text', 'pictures', 'about', 'need', 'status', 'claims')))
        lines[-1]['problems'] = problems(row['problems'])
        lines[-1]['shots'] = [dict((k, shot[k]) for k in ('media', 'kind', 'caption', 'title', 'author', 'site', 'page', 'date', 'rights',
                                                          'license', 'license_url')) for shot in row['shots']]
        for shot, view in zip(row['shots'], lines[-1]['shots']):
            view['problems'] = problems(shot['problems'])
    return dict(facts, version=1, lines=lines)


def write(pack):
    """(the pack's folder, its lines). Files a former build put there and no line uses now are removed;
    anything else in the folder is left alone."""
    folder = state.session.project_dir(FOLDER)
    media = os.path.join(folder, MEDIA)
    os.makedirs(media, exist_ok=True)
    before = shared_files.read_json(os.path.join(folder, 'pack.json'))
    rows, entries, copied = pack_status.report(pack), [], set()
    saved = pack_status.saved_files()
    for row in rows:
        for position, shot in enumerate(row['shots'], 1):
            shot['media'] = shot['shown'] = None
            if shot['counts']:              # one that shows something else is named on the page, not handed over
                name = _name(row['number'], position, shot)
                _copy(shot['file'], os.path.join(media, name))
                copied.add(name)
                shot['media'] = shot['shown'] = '%s/%s' % (MEDIA, name)
                entries.append(pack_status.entry_of(shot['ref'], saved))
    facts = _facts(pack, rows)
    transcripts.write_text(os.path.join(folder, 'index.html'), pack_html.render(facts))
    _sources(rows, os.path.join(folder, 'sources.csv'))
    credits = credit_lines.credit_sources(entries)
    transcripts.write_text(os.path.join(folder, 'credits.txt'),
                           (credit_lines.credits_text(credits, 'txt') if credits else 'No shot to credit yet.') + '\n')
    table, warnings = story_angles.fact_sheet(claim_sources.all_claims())
    transcripts.write_text(os.path.join(folder, 'fact_sheet.md'), '# Fact sheet: %s\n\n%s\n%s\n' % (
        facts['subject'], ''.join('- Check: %s\n' % w for w in warnings), table or 'No sourced figures yet.'))
    transcripts.write_text(os.path.join(folder, 'pack.json'),
                           json.dumps(_public(facts), ensure_ascii=False, indent=2, default=app.json_default) + '\n')
    for name in set(os.path.basename(str(s.get('media') or '')) for l in before.get('lines') or []
                    for s in l.get('shots') or []) - copied - {''}:
        state.session.images.remove_file(os.path.join(media, name))
    return folder, rows
