"""Saving a company's logo or its icon (the square mark) into logos/, with a look at it on white and on dark.

The logo comes from Wikidata/Commons (rendered from the SVG at the size asked). The icon: Wikidata's small logo
or icon, else the mark cut from the logo when the logo is a mark beside its name, else the icons the company's
own site names, else its app's App Store icon - the largest; a plain background is made transparent (the
picture as published is kept next to it). A picture smaller than a video needs is said."""

import io
import os

from PIL import Image as PILImage

from cuttings.mcp_server import browsing, imaging, logo_sources, state
from cuttings.media import logo_marks
from cuttings.research import wiki
from cuttings.search.images.settings import DEFAULT_USER_AGENT

SMALL = 512             # an icon under this many pixels is soft once enlarged in a video frame
TRADEMARK = ' - a trademark: use it to identify the company, not to suggest endorsement'


def tone(picture):
    """Average brightness (0-1) of the logo's visible pixels."""
    rgba = picture.convert('RGBA')
    grey, alpha = rgba.convert('L'), rgba.getchannel('A')
    visible = [g for g, a in zip(grey.get_flattened_data() if hasattr(grey, 'get_flattened_data') else grey.getdata(),
                                 alpha.get_flattened_data() if hasattr(alpha, 'get_flattened_data') else alpha.getdata()) if a > 128]
    return sum(visible) / (255.0 * len(visible)) if visible else 0.5


def recolour(picture, colour):
    """The logo in one colour, with its transparency kept (a white version for dark backgrounds)."""
    rgba = picture.convert('RGBA')
    flat = PILImage.new('RGBA', rgba.size, colour + (255,))
    flat.putalpha(rgba.getchannel('A'))
    return flat


def preview(path, on_dark=None):
    """The logo on white and on dark, side by side (shows that the background is transparent); on_dark:
    the version made for dark backgrounds, when there is one."""
    with imaging.open_image(path) as logo:
        logo = logo.convert('RGBA')
        logo.thumbnail((460, 300))
        dark_logo = logo
        if on_dark:
            with imaging.open_image(on_dark) as other:
                dark_logo = other.convert('RGBA')
                dark_logo.thumbnail((460, 300))
        sheet = PILImage.new('RGB', (1000, 360), 'white')
        sheet.paste((30, 30, 30), (500, 0, 1000, 360))
        for left, picture in ((0, logo), (500, dark_logo)):
            sheet.paste(picture, (left + (500 - picture.width) // 2, (360 - picture.height) // 2), picture)
    out = io.BytesIO()
    sheet.save(out, 'JPEG', quality=88)
    return out.getvalue()


def commons_file(name, size):
    """(RGBA picture, Commons item) of a Commons file rendered `size` pixels wide, or (None, None)."""
    item = (wiki.files(browsing.fetch_json(wiki.file_url('File:' + name, size))) or [None])[0]
    if not item:
        return None, None
    folder = state.session.project_dir('logos')
    status, _, temp = state.session.images.fetch_to_file(item.get('thumb') or item['url'], folder, DEFAULT_USER_AGENT, 30)
    if status != 'success':
        return None, item
    try:
        with imaging.open_image(temp) as picture:
            return picture.convert('RGBA'), item
    finally:
        state.session.images.remove_file(temp)


def save(picture, stem, kind, size):
    """Saves the picture as '<stem> <kind>.png' (scaled down to size wide when larger) and, when it would
    disappear on one background, a white or black version. Returns (path, extra path or None, on_dark, facts)."""
    folder = state.session.project_dir('logos')
    if picture.width > size:  # Commons renders standard widths (e.g. 1280 for 1024): scale to what was asked
        picture = picture.resize((size, max(1, round(picture.height * size / picture.width))), PILImage.LANCZOS)
    path = os.path.join(folder, '%s %s.png' % (stem, kind))
    picture.save(path, 'PNG')
    transparent = picture.getextrema()[3][0] < 255
    shade, extra, on_dark = tone(picture), None, None
    if transparent and shade < 0.3:      # a dark logo disappears on a dark background
        extra = on_dark = os.path.join(folder, '%s %s (white).png' % (stem, kind))
        recolour(picture, (255, 255, 255)).save(extra, 'PNG')
    elif transparent and shade > 0.85:   # a white logo disappears on a light background
        extra = os.path.join(folder, '%s %s (black).png' % (stem, kind))
        recolour(picture, (0, 0, 0)).save(extra, 'PNG')
    return path, extra, on_dark, {'width': picture.width, 'height': picture.height, 'transparent': transparent}


def background_line(extra, on_dark, kind='logo'):
    if not extra:
        return []
    return ['The %s is %s, so it disappears on %s backgrounds: a %s version for those is saved as %s'
            % (kind, 'dark' if on_dark else 'white', 'dark' if on_dark else 'light', 'white' if on_dark else 'black', extra)]


def small_line(width, height, size, kind='logo'):
    """A warning when the picture is small for a video, or smaller than asked."""
    side = max(width, height)
    if side < SMALL:
        return ['SMALL: the %s is only %dx%d - soft once enlarged in a video frame (%d px or more is safe). Look for '
                'a larger one (icon=True tries the company\'s own site and its app\'s icon) before using it large.'
                % (kind, width, height, SMALL)]
    if width < size * 0.9:
        return ['The source is %d px wide, less than the %d asked: saved at its own size, not enlarged.' % (width, size)]
    return []


def candidates(name, entity, size, site):
    """Icons of the company, best first: [(RGBA picture or None, how, source address, licence, svg bytes)]."""
    found = []
    for file_name in wiki.logo_files(entity, wiki.ICON)[:1]:
        picture, item = commons_file(file_name, size)
        if picture is not None:
            return [(picture, "Wikidata's small logo or icon (%s)" % file_name, item['page'], wiki.licence_text(item), None)]
    for file_name in wiki.logo_files(entity)[:2]:
        picture, item = commons_file(file_name, max(size * 3, 2048))
        whole = logo_marks.whole_mark(picture) if picture is not None else None
        box = whole or (logo_marks.cut_mark(picture) if picture is not None else None)
        if box:
            how = ('its logo %s, itself a mark' % file_name if whole else
                   'cut from its logo %s (the mark beside its name): look at it' % file_name)
            return [(picture.crop(box), how, item['page'], wiki.licence_text(item), None)]
    site = site or next(iter(wiki.entity_facts(entity).get('websites') or []), None) if entity else site
    svg = None
    if site:
        for address, side, how in logo_sources.site_icons(site)[:6]:
            picture, data = logo_sources.picture(address)
            if picture is None and data and b'<svg' in data[:2000].lower():
                svg = svg or (data, address)
            elif picture is not None:
                found.append((picture.convert('RGBA'), how, address, 'from the company\'s own site', None))
    app = logo_sources.app_icon(name)
    if app:
        picture, _ = logo_sources.picture(app[0])
        if picture is not None:
            found.append((picture.convert('RGBA'), "its app's App Store icon (%s, by %s)" % (app[1], app[2]), app[0],
                          "the app's icon on Apple's App Store", None))
    found.sort(key=lambda f: -max(f[0].size))
    if svg and found:
        found[0] = found[0][:4] + (svg,)
    return found

