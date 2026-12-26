"""Pictures: opening untrusted files safely, contact sheets, fingerprints of saved
pictures (duplicates), video-ready copies."""

import io
import os
import re
import threading

from PIL import Image as PILImage, ImageDraw, ImageFont

from cuttings.mcp_server import config


def open_image(source):
    """Open a picture with Pillow, only in the common safe formats."""
    return PILImage.open(source, formats=config.SAFE_IMAGE_FORMATS)


def jpeg(image, width=None, quality=82):
    """A PIL image as JPEG bytes, scaled down to width if wider."""
    image = image.convert('RGB')
    if width and image.width > width:
        image = image.resize((width, max(1, round(image.height * width / image.width))))
    out = io.BytesIO()
    image.save(out, 'JPEG', quality=quality)
    return out.getvalue()


def contact_sheet(tiles, columns=config.SHEET_COLUMNS, tile_width=config.TILE_WIDTH, tile_height=config.TILE_HEIGHT):
    """tiles: list of (label, PIL image). One JPEG with the pictures in a numbered grid."""
    rows = (len(tiles) + columns - 1) // columns
    label_height = 22
    sheet = PILImage.new('RGB', (columns * tile_width, rows * (tile_height + label_height)), 'white')
    draw = ImageDraw.Draw(sheet)
    try:
        font = ImageFont.load_default(size=16)
    except TypeError:  # older Pillow
        font = ImageFont.load_default()
    for index, (label, picture) in enumerate(tiles):
        x = (index % columns) * tile_width
        y = (index // columns) * (tile_height + label_height)
        thumb = picture.convert('RGB')
        thumb.thumbnail((tile_width - 8, tile_height - 4))
        sheet.paste(thumb, (x + (tile_width - thumb.width) // 2, y + (tile_height - thumb.height) // 2))
        draw.rectangle([x, y + tile_height, x + tile_width, y + tile_height + label_height], fill='black')
        draw.text((x + 6, y + tile_height + 3), label, fill='white', font=font)
    return jpeg(sheet, quality=80)


def parts(path, part, part_height=config.PART_HEIGHT, scale=1):
    """Part number part (1-based) of a long image, and how many parts there are. scale: how much sharper
    the image was captured (a part covers the same length of page at any scale)."""
    part_height = int(part_height * max(1, scale))
    with open_image(path) as picture:
        total = max(1, (picture.height + part_height - 1) // part_height)
        part = min(max(1, part), total)
        top = (part - 1) * part_height
        piece = picture.crop((0, top, picture.width, min(picture.height, top + part_height)))
        return jpeg(piece, config.SHOWN_WIDTH), part, total


def image_file_name(images, record):
    """File name for a downloaded image: the name in its address, or the search words when the address
    holds a random token (e.g. 'q345-mAstem2mgG91ydbtM4LJ...'). A picture found on a page (found_on) is named
    by the title the page gives it: a site names many files alike ('poster.jpg')."""
    ending = re.search(r'\.(jpe?g|png|webp|gif|avif)$', record['url'].split('?')[0].split('#')[0], re.I)
    extension = record.get('format') or (ending.group(1).lower().replace('jpeg', 'jpg') if ending else 'jpg')
    titled = images.sanitize_filename(record.get('title') or '')[:60].strip() if record.get('found_on') else ''
    if titled:
        return titled + '.' + extension
    name = images.clean_image_name(record['url'], extension)
    stem = name[:-(len(extension) + 1)]
    if len(stem) > 50 or not re.search(r'[A-Za-z]{3}', stem):
        name = (images.sanitize_filename(record.get('query') or '') or 'image')[:60].strip() + '.' + extension
    return name


MIN_VIDEO_PX, MAX_VIDEO_PX = 320, 8000
SAME_PICTURE_BITS = 4   # pictures whose fingerprints differ in at most this many of 64 bits are the same


def fingerprint(path):
    """(sha256 of the bytes, 64-bit difference hash of the picture as hex): the first finds exact copies,
    the second the same photo resized or recompressed (from another address or site)."""
    import hashlib
    digest = hashlib.sha256()
    with open(path, 'rb') as f:
        for block in iter(lambda: f.read(1 << 20), b''):
            digest.update(block)
    try:
        with open_image(path) as picture:
            small = picture.convert('L').resize((9, 8), PILImage.LANCZOS)
            pixels = list(small.get_flattened_data() if hasattr(small, 'get_flattened_data') else small.getdata())
        bits = 0
        for row in range(8):
            for column in range(8):
                bits = bits << 1 | (pixels[row * 9 + column] > pixels[row * 9 + column + 1])
        picture_hash = '%016x' % bits
    except Exception:
        picture_hash = None
    return digest.hexdigest(), picture_hash


_fingerprints, _fingerprints_lock = {}, threading.Lock()


def _known_fingerprint(path):
    """_fingerprint of a file already in a project, remembered while the file is unchanged (older manifest
    entries have none: without this, each download decoded every older picture again)."""
    try:
        stat = os.stat(path)
    except OSError:
        return None, None
    key = (path, stat.st_size, stat.st_mtime)
    with _fingerprints_lock:
        if key in _fingerprints:
            return _fingerprints[key]
    found = fingerprint(path)
    with _fingerprints_lock:
        if len(_fingerprints) > 20000:
            _fingerprints.clear()
        _fingerprints[key] = found
    return found


def same_picture(entries, digest, picture_hash):
    """The manifest entry of a picture already in the project that is the same as this one, or None.
    Older entries without fingerprints are fingerprinted from their files. A flat picture's fingerprint
    (nearly all 0s or 1s) says nothing, so such pictures only match as exact copies."""
    for entry in entries:
        if entry.get('type') != 'image' or not entry.get('file'):
            continue
        if not entry.get('sha256') and os.path.isfile(entry['file']):
            entry['sha256'], entry['dhash'] = _known_fingerprint(entry['file'])
        if entry.get('sha256') == digest:
            return entry
        if picture_hash and entry.get('dhash') and 8 <= bin(int(picture_hash, 16)).count('1') <= 56 and \
                bin(int(picture_hash, 16) ^ int(entry['dhash'], 16)).count('1') <= SAME_PICTURE_BITS:
            return entry
    return None


def video_ready(path, max_px):
    """A copy of a downloaded picture for the edit, next to the original: the longest side scaled down to
    max_px (never enlarged), turned upright (camera orientation), in RGB; JPEG at quality 92, or PNG when
    the picture has transparency. Returns (path of the copy or the original when it is small enough, note)."""
    from PIL import ImageOps
    with open_image(path) as picture:
        rotated = picture.getexif().get(0x0112, 1) not in (0, 1)  # the camera's orientation tag
        picture = ImageOps.exif_transpose(picture)
        width, height = picture.size
        has_alpha = picture.mode in ('RGBA', 'LA', 'PA') or (picture.mode == 'P' and 'transparency' in picture.info)
        if max(width, height) <= max_px and not rotated and picture.mode in ('RGB', 'RGBA', 'L'):
            return path, 'already %dx%d: no copy needed' % (width, height)
        if max(width, height) > max_px:
            factor = max_px / float(max(width, height))
            picture = picture.resize((max(1, round(width * factor)), max(1, round(height * factor))), PILImage.LANCZOS)
        stem = os.path.splitext(path)[0]
        if has_alpha:
            copy = '%s (%dpx).png' % (stem, max_px)
            picture.convert('RGBA').save(copy + '.part', 'PNG')
        else:
            copy = '%s (%dpx).jpg' % (stem, max_px)
            picture.convert('RGB').save(copy + '.part', 'JPEG', quality=92, optimize=True)
        os.replace(copy + '.part', copy)
        return copy, '%dx%d' % picture.size
