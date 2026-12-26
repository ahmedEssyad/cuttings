"""Brand colours from a logo: SVG colours, pixel shares, readable text colour, swatches."""

import re


# ------------------------------------------------------------------ brand colours
def _hex(rgb):
    return '#%02x%02x%02x' % tuple(int(round(v)) for v in rgb[:3])


def svg_colours(svg_text):
    """The colours written in an SVG (fill, stroke, stop-color, style), in order of first use."""
    found = []
    for match in re.finditer(r'#([0-9a-fA-F]{6}|[0-9a-fA-F]{3})\b|rgb\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*\)', svg_text or ''):
        if match.group(1):
            value = match.group(1)
            if len(value) == 3:
                value = ''.join(c * 2 for c in value)
            colour = '#' + value.lower()
        else:
            colour = _hex([int(match.group(i)) for i in (2, 3, 4)])
        if colour not in found:
            found.append(colour)
    return found


def logo_colours(png_path, svg_path=None, minimum=0.02):
    """[(hex, share of the logo's visible pixels)], largest first. With the SVG, its exact colours (each pixel
    counts for the nearest one); without, the main colours found in the pixels."""
    import numpy as np
    from PIL import Image
    with Image.open(png_path) as picture:
        rgba = np.array(picture.convert('RGBA')).reshape(-1, 4).astype(float)
    if rgba[:, 3].min() < 250:
        pixels = rgba[rgba[:, 3] > 128][:, :3]
    else:  # no transparency: leave out a white background (the corner colour, when it is near white)
        corner = rgba[0, :3]
        pixels = rgba[:, :3]
        if corner.min() > 235:
            pixels = pixels[np.abs(pixels - corner).sum(axis=1) > 40]
    if not len(pixels):
        return []
    if len(pixels) > 60000:
        pixels = pixels[np.random.default_rng(0).choice(len(pixels), 60000, replace=False)]
    exact = []
    if svg_path:
        try:
            with open(svg_path, encoding='utf-8', errors='replace') as f:
                exact = svg_colours(f.read())
        except OSError:
            exact = []
    if exact:
        palette = np.array([[int(c[i:i + 2], 16) for i in (1, 3, 5)] for c in exact], dtype=float)
        distances = np.linalg.norm(pixels[:, None, :] - palette[None, :, :], axis=2)
        nearest, closeness = distances.argmin(axis=1), distances.min(axis=1)
        shares = [(exact[i], float(((nearest == i) & (closeness < 60)).sum()) / len(pixels)) for i in range(len(exact))]
        found = sorted([(h, round(s, 3)) for h, s in shares if s >= minimum], key=lambda x: -x[1])
        if found:
            return found
    import cv2
    k = int(min(5, len(np.unique(pixels.astype(int), axis=0))))
    if k < 1:
        return []
    _, labels, centers = cv2.kmeans(pixels.astype(np.float32), k, None,
                                    (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 30, 0.5), 3, cv2.KMEANS_PP_CENTERS)
    counts = np.bincount(labels.ravel(), minlength=k) / float(len(labels))
    return sorted([(_hex(centers[i]), round(float(counts[i]), 3)) for i in range(k) if counts[i] >= minimum],
                  key=lambda x: -x[1])


def _luminance(hex_value):
    channels = []
    for i in (1, 3, 5):
        c = int(hex_value[i:i + 2], 16) / 255.0
        channels.append(c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4)
    return 0.2126 * channels[0] + 0.7152 * channels[1] + 0.0722 * channels[2]


def text_colour(hex_value):
    """'white' or 'black': whichever reads better on this colour (WCAG contrast)."""
    lum = _luminance(hex_value)
    return 'white' if (1.05 / (lum + 0.05)) >= ((lum + 0.05) / 0.05) else 'black'


def swatches(colours, size=180):
    """A strip of colour swatches with their hex values."""
    from PIL import Image, ImageDraw, ImageFont
    strip = Image.new('RGB', (size * max(1, len(colours)), size + 40), 'white')
    draw = ImageDraw.Draw(strip)
    try:
        font = ImageFont.load_default(size=20)
    except TypeError:
        font = ImageFont.load_default()
    for i, colour in enumerate(colours):
        draw.rectangle([i * size, 0, (i + 1) * size - 4, size], fill=colour['hex'])
        draw.text((i * size + 10, size - 30), colour['hex'], fill=text_colour(colour['hex']), font=font)
        draw.text((i * size + 10, size + 8), '%d%%' % round(colour['share'] * 100) if colour.get('share') else 'official',
                  fill='black', font=font)
    return strip


def palette_sheet(colours, found, size=150):
    """One picture of a full palette (palettes.full): the brand's colours with where each comes from, the five
    colours on a dark and on a light ground, and the main colour's scale."""
    from PIL import Image, ImageDraw, ImageFont
    try:
        font, small = ImageFont.load_default(size=18), ImageFont.load_default(size=13)
    except TypeError:
        font = small = ImageFont.load_default()
    roles = ('shade', 'ink', 'muted', 'accent', 'alarm')
    columns = max(len(colours), len(roles), 10)
    width, row = size * columns, size + 34
    sheet = Image.new('RGB', (width, row * 3 + 70), 'white')
    draw = ImageDraw.Draw(sheet)

    def swatch(x, y, wide, colour, label, note):
        draw.rectangle([x, y, x + wide - 4, y + size], fill=colour, outline='#cccccc')
        draw.text((x + 8, y + size - 26), colour, fill=text_colour(colour), font=font)
        draw.text((x + 8, y + 6), label, fill=text_colour(colour), font=small)
        draw.text((x + 4, y + size + 6), note[:int(wide / 7.5)], fill='black', font=small)
    for i, colour in enumerate(colours[:columns]):
        label = 'main' if colour['hex'] == found['primary']['hex'] else ''
        swatch(i * size, 0, size, colour['hex'], label, colour['source'])
    for line, (name, key) in enumerate((('on dark', 'on_dark'), ('on light', 'on_light')), 1):
        wide = width // len(roles)
        for i, role in enumerate(roles):
            one = found[key][role]
            note = '%s: %s%s' % (name, one['from'], ', contrast %.1f' % one['contrast'] if one.get('contrast') else '')
            swatch(i * wide, line * row, wide, one['hex'], role, note)
    steps = list(found['scale'].items())
    wide = width // len(steps)
    for i, (step, colour) in enumerate(steps):
        draw.rectangle([i * wide, row * 3, (i + 1) * wide - 2, row * 3 + 44], fill=colour)
        draw.text((i * wide + 6, row * 3 + 48), step, fill='black', font=small)
    return sheet
