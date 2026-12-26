"""brand_palette: an entity's own colours, and the full palette a video needs from them."""
import json
import os

from mcp.server.mcpserver import Image
from mcp.server.mcpserver.exceptions import ToolError

from cuttings.mcp_server import (
    app, asset_checks, brand_sites, imaging, profiles, state, transcripts)
from cuttings.mcp_server.tools import commons
from cuttings.media import brand_colours, palettes, timed_words

ROLES = ('shade', 'ink', 'muted', 'accent', 'alarm')


def own_colours(found, name, site=True):
    """(colours, notes): the entity's colours, the most official first - Wikidata's official colour, the
    colours of its logo by how much of it they cover, then what its own site states."""
    colours = [{'hex': c.lower(), 'share': None, 'source': 'Wikidata official colour'} for c in found.get('colours') or []]
    notes = []

    def add(hex_value, source, share=None, uses=None):
        if not any(c['hex'] == hex_value for c in colours):
            colours.append({'hex': hex_value, 'share': share, 'source': source, 'uses': uses})
    logo = asset_checks.logo_for(found)
    if logo is None:
        try:
            commons.get_logo(name, wikidata_id=found.get('wikidata'))
            logo = asset_checks.logo_for(found)
        except ToolError as e:
            notes.append('no logo found (%s)' % str(e).split('\n')[0][:120])
    if logo:
        svg = os.path.splitext(logo)[0] + '.svg'
        for hex_value, share in palettes.merged(brand_colours.logo_colours(logo, svg if os.path.isfile(svg) else None)):
            add(hex_value, 'logo (%s)' % ('SVG' if os.path.isfile(svg) else 'pixels'), share)
    if site:
        domains = found.get('domains') or []
        if not domains:
            notes.append('no official site is known for it (profile add_entity domains=[...])')
        for domain in domains[:1]:
            stated, why = brand_sites.colours(domain)
            for colour in stated:
                add(colour['hex'], colour['source'].replace('site:', '%s:' % domain), uses=colour.get('uses'))
            if why:
                notes.append(why)
    return colours, notes


@app.server.tool(structured_output=False)
def brand_palette(entity: str, site: bool = True) -> list:
    """The entity's own colours and the full palette a video needs from them, instead of guessing.
    Its colours, the most official first: Wikidata's official colour, the colours of its official logo (exact
    values from the logo's SVG, ranked by how much of the logo they cover), and what its own site states (its
    theme colour, its style variables named brand / primary / accent, the colours its styles use most;
    site=False leaves the site out). From them: the main colour and the others, its own near-black and
    near-white when it has them, the main colour's scale of tints and shades (50-900), and the five colours
    to draw with on a dark and on a light ground - shade (the ground), ink (text), muted (quiet text and
    marks), accent (the one keyword colour) and alarm (a fall or a loss: red, or amber when the brand itself
    is red). Each says whether it is the brand's own, its own colour adjusted to be readable on that ground,
    or derived from its hue, with its contrast against the ground. Saved in the profile, as JSON and as one
    picture in data/. Only black, white and greys found: the colours are listed, no palette is made."""
    found = profiles.entity_with_facts(entity)
    name = found['name']
    colours, notes = own_colours(found, name, site)
    if not colours:
        raise ToolError('No colours found for %s: %s.' % (name, '; '.join(notes) or 'no official colour, logo or site'))
    palette = palettes.full(colours)
    current = profiles.read_profile()
    in_profile = False
    for e in current.get('entities') or []:
        if timed_words.fold(e['name']) == timed_words.fold(name):
            e['palette'], in_profile = colours, True
            if palette:
                e['palette_full'] = dict(palette, primary=palette['primary']['hex'],
                                         secondary=[c['hex'] for c in palette['secondary']])
            profiles.save_profile(current)
            break
    folder = state.session.project_dir('data')
    base = os.path.join(folder, '%s palette' % state.session.images.sanitize_filename(name))
    sheet = brand_colours.palette_sheet(colours, palette) if palette else brand_colours.swatches(colours)
    sheet.save(base + '.png')
    record = {'entity': name, 'colours': colours, 'palette': palette, 'notes': notes, 'picture': base + '.png'}
    transcripts.write_text(base + '.json', json.dumps(record, indent=2, ensure_ascii=False, default=app.json_default))
    app.data('brand_palette', **record)
    lines = ['Colours of %s (the most official first):' % name]
    for c in colours:
        detail = ', %d%% of the logo' % round(c['share'] * 100) if c.get('share') else ''
        lines.append('  %s  %s%s  (text on it: %s)' % (c['hex'], c['source'], detail, brand_colours.text_colour(c['hex'])))
    if palette:
        lines.append('Main colour: %s (%s)%s' % (palette['primary']['hex'], palette['primary']['source'],
                                                '; others: %s' % ', '.join(c['hex'] for c in palette['secondary'])
                                                if palette['secondary'] else ''))
        for key, title in (('on_dark', 'On a dark ground'), ('on_light', 'On a light ground')):
            lines.append('%s: %s' % (title, ', '.join(
                '%s %s (%s%s)' % (role, palette[key][role]['hex'], palette[key][role]['from'],
                                  ', contrast %.1f' % palette[key][role]['contrast'] if palette[key][role].get('contrast') else '')
                for role in ROLES)))
        lines.append('Scale of the main colour: %s' % ' '.join('%s %s' % item for item in palette['scale'].items()))
        lines.append('own = the brand\'s colour as it is; adjusted = its colour made lighter or darker to be readable '
                     'on that ground; derived = from its hue (not a brand colour: say so if asked).')
    else:
        lines.append('Only black, white and greys: no palette was made from them (a brand without a colour of its '
                     'own takes the story\'s mood instead).')
    lines += ['Note: %s' % note for note in notes]
    lines.append('Saved: %s and .json%s' % (base + '.png', ', and in the profile' if in_profile else ''))
    return ['\n'.join(lines), Image(data=imaging.jpeg(sheet), format='jpeg')]
