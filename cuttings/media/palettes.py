"""A full palette from a brand's own colours: which colour is the main one, the others, its neutrals, a scale
of tints and shades, and the colours a video needs on a dark and on a light ground (text, quiet text, the one
accent, a colour for a fall, the ground) - each marked as the brand's own, adjusted to be readable, or derived.
Colour sums only: no network."""
import colorsys
import re
from collections import Counter

RED_HUE, ALARM_RED, ALARM_AMBER = 0.0, '#e5484d', '#ffb224'
TEXT_CONTRAST, MARK_CONTRAST = 4.5, 3.0      # WCAG: text, and large text or graphic marks
SCALE_STEPS = ((50, 0.96), (100, 0.91), (200, 0.82), (300, 0.71), (400, 0.60), (500, 0.50), (600, 0.41),
               (700, 0.32), (800, 0.23), (900, 0.14))
COLOUR = re.compile(r'#([0-9a-fA-F]{8}|[0-9a-fA-F]{6}|[0-9a-fA-F]{3})\b|'
                    r'rgba?\(\s*(\d{1,3})[\s,]+(\d{1,3})[\s,]+(\d{1,3})(?:[\s,/]+([\d.]+%?))?\s*\)')
VARIABLE = re.compile(r'--([\w-]+)\s*:\s*([^;}{]+)')
BRAND_NAMES = re.compile(r'brand|primary|accent|main|theme|secondary|highlight|cta|link', re.I)
# states of a control, cookie notices and surfaces: a site's working colours, not its brand
NOT_BRAND = re.compile(r'disabled|hover|pressed|active|focus|visited|onetrust|cookie|consent|shadow|border|overlay|'
                       r'error|success|warning|danger|-bg\b|background|surface|-light|-dark|-medium', re.I)
META_COLOUR = re.compile(r'<meta\b[^>]*name=["\'](theme-color|msapplication-TileColor)["\'][^>]*>', re.I)


def rgb(hex_value):
    return tuple(int(hex_value[i:i + 2], 16) for i in (1, 3, 5))


def to_hex(red, green, blue):
    return '#%02x%02x%02x' % tuple(min(255, max(0, int(round(v)))) for v in (red, green, blue))


def parse(text):
    """The first colour written in text ('#abc', '#aabbcc', 'rgb(1, 2, 3)') as '#rrggbb', or None. A colour
    that is mostly transparent is not one."""
    match = COLOUR.search(text or '')
    return _colour(match) if match else None


def _colour(match):
    if match.group(1):
        value = match.group(1)
        if len(value) == 3:
            value = ''.join(c * 2 for c in value)
        if len(value) == 8 and int(value[6:], 16) < 128:
            return None
        return '#' + value[:6].lower()
    alpha = match.group(5)
    if alpha and (float(alpha.rstrip('%')) / (100.0 if alpha.endswith('%') else 1.0)) < 0.5:
        return None
    return to_hex(*(int(match.group(i)) for i in (2, 3, 4)))


def luminance(hex_value):
    parts = [c / 255.0 for c in rgb(hex_value)]
    parts = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in parts]
    return 0.2126 * parts[0] + 0.7152 * parts[1] + 0.0722 * parts[2]


def contrast(first, second):
    """The WCAG contrast of two colours, 1 (the same) to 21 (black on white)."""
    lighter, darker = sorted((luminance(first), luminance(second)), reverse=True)
    return round((lighter + 0.05) / (darker + 0.05), 2)


def hls(hex_value):
    return colorsys.rgb_to_hls(*(c / 255.0 for c in rgb(hex_value)))


def from_hls(hue, light, saturation):
    return to_hex(*(c * 255 for c in colorsys.hls_to_rgb(hue % 1.0, min(1, max(0, light)), min(1, max(0, saturation)))))


def is_neutral(hex_value):
    """Black, white and greys (also the faintly tinted ones): not a brand's colour, its ground or its text."""
    _, light, saturation = hls(hex_value)
    return saturation < 0.15 or light < 0.06 or light > 0.96


def _vivid(hex_value):
    """A colour with a hue of its own: not a grey, a pale tint or a near-black."""
    _, light, saturation = hls(hex_value)
    return 0.15 <= light <= 0.85 and saturation >= 0.25


def distance(first, second):
    return sum((a - b) ** 2 for a, b in zip(rgb(first), rgb(second))) ** 0.5


def merged(shares, near=16):
    """[(hex, share)] with near twins counted as one colour (a logo drawn with two almost equal blues): the
    larger one keeps the name and gets both shares. Largest first."""
    kept = []
    for colour, share in sorted(shares, key=lambda item: -item[1]):
        twin = next((k for k in kept if distance(k[0], colour) <= near), None)
        if twin:
            twin[1] = round(twin[1] + share, 3)
        else:
            kept.append([colour, share])
    return sorted(((colour, share) for colour, share in kept), key=lambda item: -item[1])


def css_colours(css):
    """(named, used) from style text: named = [(variable name, hex)] for custom properties whose name says
    brand, primary, accent...; used = Counter of every colour written."""
    named, used = [], Counter()
    for name, value in VARIABLE.findall(css or ''):
        colour = parse(value)
        if colour and BRAND_NAMES.search(name) and not NOT_BRAND.search(name) and not is_neutral(colour) \
                and not any(colour == other for _, other in named):
            named.append((name, colour))
    for match in COLOUR.finditer(css or ''):
        colour = _colour(match)
        if colour:
            used[colour] += 1
    return named, used


def site_colours(html, styles=(), manifest=None, most=4):
    """The colours a site states as its own, most telling first: [{'hex', 'source', 'uses'}]. Its theme colour
    (the meta tag browsers tint their bars with, the web app manifest), its style variables named brand /
    primary / accent, then the non-grey colours its styles use most."""
    found = []

    def add(colour, source, uses=None):
        if colour and not any(c['hex'] == colour for c in found):
            found.append({'hex': colour, 'source': source, 'uses': uses})
    for tag in META_COLOUR.finditer(html or ''):
        content = re.search(r'content=["\']([^"\']+)', tag.group(0), re.I)
        add(parse(content.group(1)) if content else None, 'site: %s' % tag.group(1).lower())
    for key in ('theme_color', 'background_color'):
        add(parse(str((manifest or {}).get(key) or '')), 'site: web app %s' % key.replace('_', ' '))
    inline = ' '.join(re.findall(r'<style[^>]*>(.*?)</style>', html or '', re.S | re.I))
    named, used = css_colours(inline + ' ' + ' '.join(styles))
    for name, colour in named[:5]:
        add(colour, 'site: style variable --%s' % name, used.get(colour))
    chromatic = [(colour, count) for colour, count in used.most_common() if _vivid(colour)]
    for colour, count in chromatic[:most]:
        if count >= 3:
            add(colour, 'site: styles (%d uses)' % count, count)
    return found


def scale(hex_value):
    """Tints and shades of a colour, 50 (lightest) to 900 (darkest): the same hue at set lightnesses."""
    hue, _, saturation = hls(hex_value)
    return dict((str(step), from_hls(hue, light, saturation)) for step, light in SCALE_STEPS)


def readable(colour, ground, wanted):
    """(colour, changed): colour made lighter or darker, keeping its hue, until it has the wanted contrast on
    ground. Unchanged when it already has it."""
    if contrast(colour, ground) >= wanted:
        return colour, False
    hue, light, saturation = hls(colour)
    step = 0.02 if luminance(ground) < 0.3 else -0.02
    for _ in range(50):
        light += step
        moved = from_hls(hue, light, saturation)
        if contrast(moved, ground) >= wanted or not 0.02 < light < 0.98:
            return moved, True
    return moved, True


def _alarm(accent):
    """A colour for a fall or a loss: red, unless the accent itself is red (then amber, so the two differ)."""
    hue, _, saturation = hls(accent)
    near_red = saturation > 0.25 and min(abs(hue - RED_HUE), 1 - abs(hue - RED_HUE)) < 0.07
    return ALARM_AMBER if near_red else ALARM_RED


def ground_set(primary, dark=True, own_dark=None, own_light=None):
    """The five colours a video draws with on one ground, each {'hex', 'from': own | adjusted | derived,
    'contrast': against the ground}: shade (the ground), ink (text), muted (quiet text and marks), accent
    (the one keyword colour) and alarm (a fall, a loss). own_dark / own_light: the brand's own near-black and
    near-white, used as ground and text when it has them."""
    hue, _, saturation = hls(primary)
    tint = min(saturation, 0.35)
    if dark:
        shade = (own_dark, 'own') if own_dark else (from_hls(hue, 0.07, tint * 0.6), 'derived')
        ink = (own_light, 'own') if own_light else (from_hls(hue, 0.96, tint * 0.25), 'derived')
        muted = (from_hls(hue, 0.66, tint * 0.3), 'derived')
    else:
        shade = (own_light, 'own') if own_light else (from_hls(hue, 0.97, tint * 0.3), 'derived')
        ink = (own_dark, 'own') if own_dark else (from_hls(hue, 0.10, tint * 0.6), 'derived')
        muted = (from_hls(hue, 0.40, tint * 0.3), 'derived')
    ground = shade[0]
    # the accent and the alarm colour mark a keyword or a figure (large type, marks): MARK_CONTRAST
    accent, moved = readable(primary, ground, MARK_CONTRAST)
    alarm, _ = readable(_alarm(accent), ground, MARK_CONTRAST)
    found = {'shade': {'hex': ground, 'from': shade[1]}}
    for role, (colour, origin) in (('ink', ink), ('muted', muted), ('accent', (accent, 'adjusted' if moved else 'own')),
                                   ('alarm', (alarm, 'derived'))):
        if role in ('ink', 'muted') and contrast(colour, ground) < TEXT_CONTRAST:
            colour, origin = readable(colour, ground, TEXT_CONTRAST)[0], 'adjusted'
        found[role] = {'hex': colour, 'from': origin, 'contrast': contrast(colour, ground)}
    return found


def full(colours):
    """The full palette from a brand's colours ([{'hex', 'source', 'share'?}], the most official first):
    {'primary', 'secondary': [...], 'neutrals': {'dark', 'light'}, 'scale', 'on_dark', 'on_light', 'text_on':
    {hex: 'white' | 'black'}}, or None when no colour is a colour (only black, white, greys)."""
    own = [c for c in colours if not is_neutral(c['hex'])]
    if not own:
        return None
    primary = own[0]
    secondary = []
    for colour in own[1:]:
        if not _vivid(colour['hex']):
            continue         # a tint or a near-black of the site's styles: the scale covers those
        if all(distance(colour['hex'], other['hex']) > 48 for other in [primary] + secondary):
            secondary.append(colour)
    greys = [c['hex'] for c in colours if is_neutral(c['hex'])]
    dark = next((g for g in greys if luminance(g) < 0.03), None)
    light = next((g for g in greys if luminance(g) > 0.85), None)
    named = [primary] + secondary[:4]
    return {'primary': primary, 'secondary': secondary[:4], 'neutrals': {'dark': dark, 'light': light},
            'scale': scale(primary['hex']),
            'on_dark': ground_set(primary['hex'], True, dark, light),
            'on_light': ground_set(primary['hex'], False, dark, light),
            'text_on': dict((c['hex'], 'white' if contrast(c['hex'], '#ffffff') >= contrast(c['hex'], '#000000')
                             else 'black') for c in named)}
