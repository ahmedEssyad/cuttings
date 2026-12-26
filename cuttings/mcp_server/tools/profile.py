"""profile."""

import os

from mcp.server.mcpserver.exceptions import ToolError

from cuttings.mcp_server import app, current_people, pacing, profiles, state
from cuttings.media import shapes as media_shapes, sizes, timed_words
from cuttings.research import asset_evidence, wiki


@app.server.tool(structured_output=False)
def profile(action: str = 'show', name: str | None = None, wikidata_id: str | None = None,
            aliases: list[str] | None = None, domains: list[str] | None = None, want: str | None = None,
            official_first: bool | None = None, rights: str | None = None, language: str | None = None,
            country: str | None = None, exact_terms: list[str] | None = None, mood: list[str] | None = None,
            words_per_second: float | None = None, shot_seconds: float | None = None,
            shots_per_minute: float | None = None, edit_size: str | None = None,
            products: list[str] | None = None, shapes: list[str] | None = None, outlets: list[str] | None = None) -> str:
    """The project's profile: what the project is about and what evidence it wants. The tools read it, so
    nothing about the subject is built in.
    action: show | check_people (who holds each role NOW, from the entity's own newest videos, else recent
    news - Wikidata can be years behind) | add_entity (name, optional wikidata_id, aliases, domains: looks the entity up on
    Wikidata - other names, official websites, YouTube channel, ticker, official colours) | remove_entity
    (name) | set (want: exact|specific|related|generic - the least specific evidence a line may use;
    official_first; rights: any|reuse|official; language; country; exact_terms: names of the event or
    products that make a picture "exact", e.g. ["Q3 2026 results", "Core Ultra 9 285K"]; mood: settings for
    atmosphere footage when real reactions are few, e.g. ["stock exchange trading floor"]; words_per_second and
    shot_seconds: how coverage counts the shots a line needs, default 2.5 and 2.5; shots_per_minute: the
    edit's pace instead of shot_seconds, e.g. 75 for a new picture every 0.8 s as in fast reels - coverage
    aims for it and reports the gap; edit_size: the edit's frame, e.g. "1920x1200" or "1080x1920" -
    download then fetches videos large enough for it and cut_clip warns against it; shapes: the shapes the cut
    is rendered in, the main one first, from 9:16, 4:5, 1:1, 16:9, e.g. ["9:16", "16:9"] - with a tall main
    shape, searches put portrait pictures and vertical videos first, download warns when a picture is too
    small to fill a shape, and coverage counts what fills a tall frame); outlets: the subject's own news sites and
    opinion columns in any country, e.g. ["lemonde.fr", "mediapart.fr"] or ["premiumtimesng.com", "punchng.com"]
    - timeline searches each of them and reads its own feed and archive.
    products (add_entity): the entity's products and brands ("iPhone", "Galaxy"); Wikidata's named products
    are added by themselves. Footage naming one of them is about the entity (a reseller's iPhone launch)."""
    current = profiles.read_profile()
    current.setdefault('entities', [])
    current.setdefault('want', 'specific')
    if action == 'add_entity':
        if not name:
            raise ToolError('add_entity needs a name.')
        found, what, passed = None, '', ''
        try:
            facts, found = profiles.wikidata_entity(name, wikidata_id)
            what = wiki.description(found)
        except ToolError:
            if not (aliases or domains):
                raise
        if found is not None and not wikidata_id and (aliases or domains) and not facts['domains'] and not (
                wiki.logo_files(found) or wiki.called(found, aliases or [])):
            # only the name is the same: a village called like the company
            passed = ('\nWikidata\'s %s %s is "%s": not used, none of the other names given is one of its. If it is the '
                      'right one, give wikidata_id.' % (facts['id'], facts['name'], what or 'not described'))
            found = None
        if found is None:
            facts = {'id': None, 'name': name, 'aliases': [], 'domains': [], 'websites': [],
                     'youtube_channels': [], 'x': [], 'tickers': [], 'colours': [], 'cik': None}
        entity = {'name': name.strip(), 'wikidata': facts['id'], 'wikidata_name': facts['name'],
                  'people': facts.get('people') or [],
                  'aliases': [a for a in ([facts['name']] if facts['name'] and facts['name'] != name else []) +
                              list(facts['aliases']) + list(aliases or []) if a and len(a) >= 2],
                  'domains': list(dict.fromkeys(list(domains or []) + facts['domains'])),
                  'products': list(dict.fromkeys(list(products or []) + list(facts.get('products') or []))),
                  'youtube_channels': facts['youtube_channels'], 'x': facts['x'], 'tickers': facts['tickers'],
                  'colours': facts['colours'], 'cik': facts['cik']}
        if not facts['id']:
            entity['not_on_wikidata'] = True
        current['entities'] = [e for e in current['entities'] if timed_words.fold(e['name']) != timed_words.fold(name)]
        current['entities'].append(entity)
        profiles.save_profile(current)
        return 'Added %s%s.%s\n%s' % (
            name, ' (Wikidata %s: %s%s - not it? give wikidata_id)' % (facts['id'], facts['name'], ', ' + what if what else '')
            if facts['id'] else '', passed, profile_text(current))
    if action == 'remove_entity':
        if not name:
            raise ToolError('remove_entity needs a name.')
        gone = profiles.entity_named(name, current['entities'])
        if not gone:
            sharing = [e['name'] for e in current['entities'] if asset_evidence.found_in(name, [e])]
            raise ToolError('No entity is called %s%s. Nothing removed.' % (
                name, '; it is another name of %s: give the one to remove' % ', '.join(sharing) if sharing else ''))
        current['entities'] = [e for e in current['entities'] if e is not gone[0]]
        profiles.save_profile(current)
        return 'Removed %s.\n%s' % (gone[0]['name'], profile_text(current))
    if action == 'set':
        if want is not None:
            if want not in profiles.WANT_LEVELS:
                raise ToolError('want is one of %s.' % ', '.join(profiles.WANT_LEVELS))
            current['want'] = want
        if rights is not None:
            if rights not in ('any', 'reuse', 'official'):
                raise ToolError('rights is any, reuse or official.')
            current['rights'] = rights
        for key, value in (('official_first', official_first), ('language', language), ('country', country),
                           ('exact_terms', exact_terms), ('mood', mood), ('words_per_second', words_per_second),
                           ('shot_seconds', shot_seconds), ('shots_per_minute', shots_per_minute)):
            if value is not None:
                current[key] = value
        if edit_size is not None:
            try:
                current['edit_size'] = '%dx%d' % sizes.parse_size(edit_size)
            except ValueError as e:
                raise ToolError(str(e) + '.')
        if shapes is not None:
            try:
                current['shapes'] = media_shapes.parse(shapes)
            except ValueError as e:
                raise ToolError(str(e) + '.')
        if outlets is not None:
            current['outlets'] = [o.strip().lower().replace('https://', '').replace('http://', '').strip('/')
                                  .removeprefix('www.') for o in outlets if o and o.strip()]
        if shots_per_minute is not None and not 1 <= float(shots_per_minute) <= 300:
            raise ToolError('shots_per_minute is between 1 and 300 (75 = a new picture every 0.8 s).')
        if shot_seconds is not None and shots_per_minute is None:
            current.pop('shots_per_minute', None)   # the last one given wins
        profiles.save_profile(current)
        return 'Saved.\n' + profile_text(current)
    if action == 'check_people':
        lines = []
        for e in ([profiles.entity_with_facts(name)] if name else [profiles.entity_with_facts(x['name']) for x in current['entities']]):
            report = current_people.people_report(e, current_people.current_people(e, force=True))
            lines.append('%s: %s' % (e['name'], '\n  '.join(report) if report else
                                     'no recent own material or news names its role holders'))
        return '\n'.join(lines) or 'No entities.'
    if action != 'show':
        raise ToolError('action is show, add_entity, remove_entity, set or check_people.')
    return profile_text(current)


def profile_text(current):
    lines = ['Profile of project %s (%s):' % (state.session.project, os.path.join(state.session.project_dir(), profiles.PROFILE_FILE)),
             'Wants: %s evidence or better; official sources first: %s; rights: %s; language %s, country %s'
             % (current.get('want', 'specific'), 'yes' if current.get('official_first', True) else 'no',
                current.get('rights', 'any'), current.get('language') or '-', current.get('country') or '-')]
    if current.get('outlets'):
        lines.append('Own outlets (timeline searches them too): %s' % ', '.join(current['outlets']))
    if current.get('exact_terms'):
        lines.append('Exact when it names: %s' % ', '.join(current['exact_terms']))
    lines.append('Pace: %s (speech %.1f words a second)' % (pacing.pace_text(current), pacing.words_per_second(current)))
    if current.get('edit_size'):
        edit = sizes.parse_size(current['edit_size'])
        lines.append('Edit size: %s (videos are downloaded at up to %dp for it)' % (
            current['edit_size'], sizes.source_height_for(edit)))
    wanted = profiles.shapes_wanted(current)
    if wanted:
        lines.append('Shapes: %s%s' % (', '.join(wanted), ' (tall first: portrait pictures and vertical videos are '
                                                          'ranked first)' if profiles.tall_project(current) else ''))
    for e in current.get('entities') or []:
        lines.append('- %s%s: also %s; products %s; sites %s; YouTube %s; tickers %s; colours %s%s' % (
            e['name'], ' (%s)' % e['wikidata'] if e.get('wikidata') else '', ', '.join(e.get('aliases') or []) or '-',
            ', '.join(e.get('products') or []) or '-',
            ', '.join(e.get('domains') or []) or '-', ', '.join(e.get('youtube_channels') or []) or '-',
            ', '.join(e.get('tickers') or []) or '-', ', '.join(e.get('colours') or []) or '-',
            '; palette %s' % ', '.join(c['hex'] for c in e['palette']) if e.get('palette') else ''))
        checked = (e.get('people_now') or {}).get('people') or []
        if checked:
            lines.append('    now (own material, checked %s): %s' % (e['people_now']['checked'], '; '.join(
                '%s - %s (%s, %s)' % (p['name'], p['role'], p['source'], p['date'] or 'undated') for p in checked)))
        if e.get('people'):
            lines.append('    people (Wikidata, corrected by the check above; can be out of date): %s' % '; '.join(
                current_people.person_text(p) for p in current_people.people_order(current_people.with_current(e['people'], checked))[:6]))
    if not current.get('entities'):
        lines.append('No entities yet: profile(action="add_entity", name="...")')
    return '\n'.join(lines)
