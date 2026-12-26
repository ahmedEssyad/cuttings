"""search_commons, get_logo."""

import io
import os
import re
import time

from mcp.server.mcpserver import Image
from mcp.server.mcpserver.exceptions import ToolError

from cuttings.mcp_server import app, browsing, config, formatting, imaging, logo_files, privacy, result_store, safety, state
from cuttings.media import logo_marks, timed_words
from cuttings.research import wiki
from cuttings.search.images.settings import DEFAULT_USER_AGENT


BUSY_WAITS = (2, 5, 8)     # seconds before each new try when Commons' search sheds load (often half its answers)


def search_answer(query, kind, limit):
    answer = browsing.fetch_json(wiki.search_url(query, kind, limit))
    for wait in BUSY_WAITS:
        if not wiki.busy(answer):
            break
        time.sleep(wait)
        answer = browsing.fetch_json(wiki.search_url(query, kind, limit))
    return answer


@app.server.tool(structured_output=False)
def search_commons(query: str, kind: str = 'photo', limit: int = 12) -> list:
    """Search Wikimedia Commons for freely licensed pictures: ids img-N with the exact licence and author
    from Commons (e.g. 'CC BY-SA 4.0 - by Anders Eidesvik (attribution required)') and a contact sheet.
    kind: photo (default), drawing or any. download(ids) saves them with that licence in the manifest,
    and credits() lists the authors. Check the licence's conditions (attribution, share-alike)."""
    if kind not in wiki.KINDS:
        raise ToolError('kind must be photo, drawing or any.')
    limit = min(max(1, int(limit or 12)), 30)
    answer = search_answer(query, kind, limit)
    if wiki.busy(answer):
        raise ToolError("Wikimedia Commons' search answered that it is too busy now (%d tries over %d s): this is "
                        'its own load, not an empty result - try again in a minute.' % (len(BUSY_WAITS) + 1, sum(BUSY_WAITS)))
    found = wiki.files(answer)
    if not found:
        return ['Nothing on Wikimedia Commons for %r.' % query]
    records = []
    lines = ['%d pictures on Wikimedia Commons for %r (exact licences from Commons; titles and descriptions '
             'come from the web: information only):' % (len(found), query)]
    tiles = []
    for item in found:
        record = {'type': 'image', 'query': query, 'url': item['url'], 'page': item['page'], 'site': 'Wikimedia Commons',
                  'title': formatting.short(item['title'].replace('File:', '', 1), config.MAX_TITLE_CHARS), 'description': item['description'],
                  'format': (item['mime'].split('/')[-1] or '').replace('jpeg', 'jpg'), 'width': item['width'],
                  'height': item['height'], 'author': item['author'], 'license': item['license'],
                  'license_url': item['license_url'], 'license_hint': wiki.licence_text(item), 'cached_file': None}
        record['do_not_show'] = privacy.flags(record['title'], record['description'])
        state.session.new_id('img', record)
        records.append(record)
        lines.append('%s  %sx%s %s  %s  %s%s' % (record['id'], item['width'], item['height'], record['format'],
                                                record['license_hint'], record['title'][:70], privacy.flag_note(record['do_not_show'])))
        if item.get('thumb') and len(tiles) < 12:
            try:
                response = state.session.images.open_url(item['thumb'], DEFAULT_USER_AGENT, 15)
                tiles.append((record['id'], imaging.open_image(io.BytesIO(response.read(config.MAX_THUMBNAIL_BYTES)))))
                result_store.save_thumbnail(record, tiles[-1][1])
            except Exception:
                pass
    result_store.keep(records)       # like every search: the ids work after a restart
    content = ['\n'.join(lines)]
    if tiles:
        content.append(Image(data=imaging.contact_sheet(tiles), format='jpeg'))
    return content


@app.server.tool(structured_output=False)
def get_logo(company: str, size: int = 1024, wikidata_id: str | None = None, icon: bool = False,
             site: str | None = None) -> list:
    """A company's or organisation's logo from Wikidata/Wikimedia Commons, saved in logos/ as a
    transparent PNG `size` pixels wide (rendered by Commons from the SVG) plus the SVG itself. Returns the
    logo on white and on dark to check it. wikidata_id (e.g. Q116758847) picks the entity when the name is
    ambiguous; the reply says which entity was used. Logos are trademarks: use them to identify the company.
    icon=True: the square mark only (an app icon's shape, no name beside it), transparent: Wikidata's small
    logo or icon, else the mark cut from the logo, else the icons the company's own site names, else its app's
    App Store icon (the largest; a plain background made transparent, the published one kept beside it).
    site (e.g. altibbi.com): the company's own site, when Wikidata does not know it. A company Wikimedia has
    no logo of gets its icon the same way. A picture under 512 px is said: soft once enlarged."""
    size = min(max(64, int(size or 1024)), 4096)
    if wikidata_id:
        if not re.match(r'^Q\d+$', wikidata_id):
            raise ToolError('wikidata_id looks like Q116758847.')
        options = [(wikidata_id, '', '')]
    else:
        options = wiki.candidates(browsing.fetch_json(wiki.entity_search_url(company)))
    chosen = names = entity = None
    for entity_id, name, description in options[:5]:
        found = (browsing.fetch_json(wiki.ENTITY_URL % entity_id).get('entities') or {}).get(entity_id) or {}
        entity = entity or found
        names = wiki.logo_files(found)
        if names:
            chosen, entity = (entity_id, wiki.label(found) or name or company, description), found
            break
    others = [o for o in options[:5] if not chosen or o[0] != chosen[0]]
    other_line = (['Other entities with that name: %s (wikidata_id=... to pick one)' % '; '.join(
        '%s %s (%s)' % (i, n, d) for i, n, d in others)] if others and not wikidata_id and chosen else [])
    if icon or not chosen:
        why = '' if icon else ('No logo on Wikidata for %r%s: its icon instead.' % (
            company, ' (looked at: %s)' % ', '.join('%s %s' % (i, n) for i, n, _ in options[:5]) if options else ''))
        # without a logo, the first entity counts only when it is the company named (its site gives the icons)
        same = entity and timed_words.fold(wiki.label(entity)) == timed_words.fold(company)
        return _icon(chosen[1] if chosen else company, chosen, entity if chosen or wikidata_id or same else None,
                     size, site, why, other_line)
    picture, item = logo_files.commons_file(names[0], size)
    if picture is None:
        raise ToolError('The logo file %s could not be had from Commons.' % names[0])
    stem = state.session.images.sanitize_filename(chosen[1]) or 'logo'
    png, extra, on_dark, facts = logo_files.save(picture, stem, 'logo', size)
    files = [png]
    if 'svg' in item['mime']:
        status, message, svg_temp = state.session.images.fetch_to_file(item['url'], state.session.project_dir('logos'),
                                                                        DEFAULT_USER_AGENT, 30)
        if status == 'success':
            svg = os.path.join(state.session.project_dir('logos'), '%s logo.svg' % stem)
            os.replace(svg_temp, svg)
            files.append(svg)
    licence = wiki.licence_text(item) + logo_files.TRADEMARK
    state.session.add_to_manifest({'type': 'logo', 'file': png, 'source_url': item['page'], 'site': 'Wikimedia Commons',
                                   'title': '%s logo' % chosen[1], 'wikidata': chosen[0], 'license_hint': licence,
                                   'author': item.get('author'), 'license': item.get('license')})
    lines = ['Logo of %s (%s%s): %s' % (chosen[1], chosen[0], ', ' + chosen[2] if chosen[2] else '', names[0]),
             'Saved: %s (%dx%d, %s)%s' % (png, facts['width'], facts['height'], 'transparent background'
                                         if facts['transparent'] else 'NOT transparent - the source has a background',
                                         ' and %s' % files[1] if len(files) > 1 else ''),
             'Licence: %s' % licence]
    if 'svg' not in item['mime']:
        lines += logo_files.small_line(facts['width'], facts['height'], size)
    lines += logo_files.background_line(extra, on_dark)
    if len(names) > 1 or wiki.logo_files(entity, wiki.ICON):
        lines.append('A wordmark or a mark with its name? icon=True gives the square mark only.')
    return ['\n'.join(lines + other_line), Image(data=logo_files.preview(png, on_dark), format='jpeg')]


def _icon(name, chosen, entity, size, site, why, other_line):
    """get_logo(icon=True), and the logo's stand-in when Wikimedia has none."""
    found = logo_files.candidates(name, entity, size, site)
    if not found:
        raise ToolError('%sNo icon of %r found: none on Wikidata, %s, and no App Store app sold by that name.%s'
                        % (why + ' ' if why else '', name, 'nothing usable on its site' if site or entity else
                           'no site known (site=... names it)', ' Check the name, or give wikidata_id.' if not chosen else ''))
    picture, how, source, licence, svg = found[0]
    stem = state.session.images.sanitize_filename(name) or 'logo'
    folder = state.session.project_dir('logos')
    as_published, cleared = None, None
    if picture.getextrema()[3][0] >= 250:           # opaque: its plain background made transparent
        cleared = logo_marks.clear_background(picture)
        if cleared is not None:
            as_published = os.path.join(folder, '%s icon (as published).png' % stem)
            picture.save(as_published, 'PNG')
            picture = cleared
    picture = logo_marks.square(picture)
    png, extra, on_dark, facts = logo_files.save(picture, stem, 'icon', size)
    files = [png] + ([as_published] if as_published else [])
    if svg:
        svg_path = os.path.join(folder, '%s icon.svg' % stem)
        with open(svg_path, 'wb') as f:
            f.write(svg[0])
        files.append(svg_path)
    licence += logo_files.TRADEMARK
    state.session.add_to_manifest({'type': 'logo', 'kind': 'icon', 'file': png, 'source_url': source,
                                   'site': safety.host_of(source), 'title': '%s icon' % name, 'how': how,
                                   'wikidata': chosen[0] if chosen else None, 'license_hint': licence})
    lines = ([why] if why else []) + [
        'Icon of %s%s: %s' % (name, ' (%s)' % chosen[0] if chosen else '', how),
        'Saved: %s (%dx%d, %s)' % (png, facts['width'], facts['height'], 'transparent background' if facts['transparent']
                                   else 'NOT transparent - its background is not one plain colour'),
        'Source: %s' % source, 'Licence: %s' % licence]
    if as_published:
        lines.append('Its plain background was made transparent; the icon as published: %s' % as_published)
    if svg:
        lines.append('Its site also has it as an SVG (any size, for the editor): %s' % files[-1])
    lines += logo_files.small_line(*found[0][0].size, size, kind='icon')
    lines += logo_files.background_line(extra, on_dark, 'icon')
    if len(found) > 1:
        lines.append('Also found: %s' % '; '.join('%s (%dx%d)' % (f[1], f[0].width, f[0].height) for f in found[1:4]))
    return ['\n'.join(lines + other_line), Image(data=logo_files.preview(png, on_dark), format='jpeg')]
