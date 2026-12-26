"""Screenshots: sizes, lazy images, whole pages, element crops, PNG files."""

import base64
import contextlib
import math
import os
import tempfile
import time


# The capture area comes from JavaScript running inside the page, which a hostile page can tamper
# with (e.g. asking for a 1,000,000 px wide capture). Every area is checked and limited here.
MAX_CAPTURE_WIDTH = 4096
MAX_CAPTURE_HEIGHT = 25000
# Pixels of one capture after scaling: below Pillow's decompression-bomb limit (about 89 million)
MAX_CAPTURE_PIXELS = 80000000


PHONE = (430, 932)        # a large phone's viewport in CSS pixels (captured at 3x: 1290 px wide)
PHONE_SCALE = 3


def set_screenshot_size(browser, width=1280, height=900, mobile=False):
    """Same width and pixel density on every screen, so screenshots are comparable and not doubled on Retina.
    mobile: a phone's viewport (the page lays itself out for a phone)."""
    from cuttings.search.google_params import HEADLESS_SCREEN  # the screen stays at least as large as the page
    metrics = {'width': int(width), 'height': int(height), 'deviceScaleFactor': 1, 'mobile': bool(mobile)}
    if not mobile:
        metrics.update(screenWidth=max(HEADLESS_SCREEN[0], int(width)), screenHeight=max(HEADLESS_SCREEN[1], int(height)))
    browser.execute_cdp_cmd('Emulation.setDeviceMetricsOverride', metrics)


@contextlib.contextmanager
def phone_view(browser, on=True, desktop_width=1280):
    """While inside: the browser is a phone (PHONE viewport, touch, Chrome for Android's user agent - Chrome's
    own device mode), so a page opened now is the one a phone gets. Afterwards it is the desktop again."""
    if not on:
        yield
        return
    from cuttings.search import google_params
    agent = google_params.phone_user_agent()
    set_screenshot_size(browser, PHONE[0], PHONE[1], mobile=True)
    browser.execute_cdp_cmd('Emulation.setTouchEmulationEnabled', {'enabled': True, 'maxTouchPoints': 5})
    if agent:
        browser.execute_cdp_cmd('Emulation.setUserAgentOverride', {
            'userAgent': agent, 'platform': 'Linux armv81',
            'userAgentMetadata': {'platform': 'Android', 'platformVersion': '10', 'architecture': '', 'model': 'K',
                                  'mobile': True}})
    try:
        yield
    finally:
        for command, values in (('Emulation.setTouchEmulationEnabled', {'enabled': False}),
                                ('Emulation.setUserAgentOverride', {'userAgent': ''})):   # '' : Chrome's own again
            try:
                browser.execute_cdp_cmd(command, values)
            except Exception:
                pass
        try:
            set_screenshot_size(browser, desktop_width)
        except Exception:
            pass


def scroll_for_lazy_images(browser, max_height=20000):
    """Scroll down the page so lazily loaded pictures appear, then back to the top."""
    browser.set_script_timeout(60)
    browser.execute_async_script("""
        const done = arguments[arguments.length - 1], limit = arguments[0];
        let y = 0;
        const step = () => {
          y += window.innerHeight;
          window.scrollTo(0, y);
          if (y < Math.min(document.body.scrollHeight, limit)) setTimeout(step, 250);
          else { window.scrollTo(0, 0); setTimeout(done, 500); }
        };
        step();""", max_height)


def page_size(browser):
    metrics = browser.execute_cdp_cmd('Page.getLayoutMetrics', {})
    size = metrics.get('cssContentSize') or metrics['contentSize']
    viewport = metrics.get('cssLayoutViewport') or metrics.get('layoutViewport') or {}
    return int(size['width']), int(size['height']), int(viewport.get('clientHeight', 0))


def safe_clip(clip):
    """clip {x, y, width, height} checked and limited: numbers, not negative, at most
    MAX_CAPTURE_WIDTH x MAX_CAPTURE_HEIGHT. Raises ValueError for an empty or invalid area."""
    try:
        x, y, width, height = (float(clip[key]) for key in ('x', 'y', 'width', 'height'))
    except (KeyError, TypeError, ValueError):
        raise ValueError('invalid capture area')
    if not all(math.isfinite(value) for value in (x, y, width, height)):
        raise ValueError('invalid capture area')
    x, y = max(0.0, x), max(0.0, y)
    width, height = min(width, MAX_CAPTURE_WIDTH), min(height, MAX_CAPTURE_HEIGHT)
    if width < 1 or height < 1:
        raise ValueError('nothing to capture (empty area)')
    return {'x': x, 'y': y, 'width': width, 'height': height}


MAX_FITTED_HEIGHT = 16000   # tallest viewport used for a whole-page capture


def capture_whole_page(browser, path, width, max_height, scale=1, settle=1.5, mobile=False):
    """Capture the whole page with the viewport made as tall as the page first, then let it settle.
    Capturing "beyond the viewport" resizes the page during the capture, and some sites (Craigslist)
    redraw for that size and break: content in a narrow strip, or nothing at all. Returns the height
    captured and the page's full height."""
    _, full_height, _ = page_size(browser)
    height = int(min(full_height, max_height, MAX_FITTED_HEIGHT))
    browser.execute_cdp_cmd('Emulation.setDeviceMetricsOverride', {
        'width': int(width), 'height': max(1, height), 'deviceScaleFactor': 1, 'mobile': bool(mobile)})
    try:
        time.sleep(settle)
        width_now, full_height, _ = page_size(browser)  # the page may have changed for the new size
        height = int(min(full_height, max_height, MAX_FITTED_HEIGHT))
        save_png(browser, path, {'x': 0, 'y': 0, 'width': width_now, 'height': height}, scale, beyond=False)
    finally:
        set_screenshot_size(browser, width, PHONE[1] if mobile else 900, mobile=mobile)
    return height, full_height


def broken_capture_reason(path, page_text_length=None):
    """Why a whole-page capture looks broken, or None: most of it blank (the page drew nothing there),
    or the content squeezed into a narrow strip (the layout broke while capturing)."""
    from PIL import Image
    with Image.open(path, formats=['PNG']) as picture:
        small = picture.convert('L')
        small.thumbnail((200, 2000))
        width, height = small.size
        pixels = small.load()
        rows = [[pixels[x, y] for x in range(width)] for y in range(height)]
    def spread(values):
        return max(values) - min(values)
    blank_rows = sum(1 for row in rows if spread(row) < 6) / float(max(1, height))
    columns = [[rows[y][x] for y in range(height)] for x in range(width)]
    used_columns = [x for x in range(width) if spread(columns[x]) >= 6]
    content_width = (used_columns[-1] - used_columns[0] + 1) / float(width) if used_columns else 0.0
    if not used_columns:
        return 'the capture is blank'
    if content_width < 0.3 and picture.size[0] >= 800:
        return 'the page\'s content fills only a narrow strip (%d%% of the width): its layout broke while capturing' % (
            round(content_width * 100))
    if blank_rows > 0.75 and picture.size[1] > 1600 and (page_text_length is None or page_text_length > 200):
        return '%d%% of the capture is blank: the page did not draw everything (it may load while you scroll)' % (
            round(blank_rows * 100))
    return None


def save_png(browser, path, clip, scale=1, beyond=True):
    """Capture clip {x, y, width, height} of the page (may extend beyond the window) into path.
    scale 1-3: Chrome renders the area that many times sharper (2 = like a Retina screen), so text stays
    crisp in a 1920 px video instead of being enlarged. Very long areas are shortened to stay within
    MAX_CAPTURE_PIXELS. Written to a temporary file first and renamed when complete."""
    clip = safe_clip(clip)
    try:
        scale = min(3.0, max(1.0, float(scale)))
    except (TypeError, ValueError):
        scale = 1.0
    if clip['width'] * clip['height'] * scale * scale > MAX_CAPTURE_PIXELS:
        clip['height'] = max(1.0, MAX_CAPTURE_PIXELS / (clip['width'] * scale * scale))
    shot = browser.execute_cdp_cmd('Page.captureScreenshot', {
        'format': 'png', 'captureBeyondViewport': bool(beyond),
        'clip': {'x': clip['x'], 'y': clip['y'], 'width': clip['width'], 'height': clip['height'], 'scale': scale}})
    handle, temp_path = tempfile.mkstemp(suffix='.part', dir=os.path.dirname(path) or '.')
    try:
        with os.fdopen(handle, 'wb') as output_file:
            output_file.write(base64.b64decode(shot['data']))
        os.replace(temp_path, path)
    except Exception:
        try:
            os.remove(temp_path)
        except OSError:
            pass
        raise


def png_size(path):
    """(width, height) of a saved PNG, read from its header."""
    import struct
    with open(path, 'rb') as f:
        header = f.read(24)
    return struct.unpack('>II', header[16:24])


def element_clip(browser, selector, padding=16):
    """Page coordinates of the first visible element matching selector, with padding, or None."""
    return browser.execute_script("""
        const selector = arguments[0], pad = arguments[1];
        for (const el of document.querySelectorAll(selector)) {
          const r = el.getBoundingClientRect();
          if (r.width < 50 || r.height < 30) continue;
          const x = Math.max(0, r.left + window.scrollX - pad), y = Math.max(0, r.top + window.scrollY - pad);
          return {x: x, y: y, width: Math.min(r.width + 2 * pad, document.documentElement.scrollWidth - x),
                  height: r.height + 2 * pad};
        }
        return null;""", selector, padding)


def wait_for_images(browser, selector=None, timeout=8):
    """Wait until the pictures in the element (or the page) have loaded."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            pending = browser.execute_script("""
                const root = arguments[0] ? document.querySelector(arguments[0]) : document;
                if (!root) return 0;
                return Array.from(root.querySelectorAll('img')).filter(img => !img.complete).length;""", selector)
        except Exception:
            return
        if not pending:
            return
        time.sleep(0.5)
