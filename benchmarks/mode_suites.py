"""The two suites of the browser-modes benchmark: rendering pages, and Google searches."""

import os
import random
import re
import statistics
import time

from PIL import Image as PILImage, ImageChops

from benchmarks import browser_modes
from cuttings.capture import page_shots
from cuttings.mcp_server import config, page_scripts, searches, sessions
from cuttings.search.images import cli


def pixels(image):
    """The image's pixel values (get_flattened_data in Pillow 13+, getdata before)."""
    return (image.get_flattened_data() if hasattr(image, 'get_flattened_data') else image.getdata())


def detail(path):
    """Standard deviation of a small grayscale copy: about 0 for a blank or flat image."""
    with PILImage.open(path) as image:
        small = image.convert('L').resize((64, max(1, image.height * 64 // image.width)))
        return statistics.pstdev(pixels(small))


def difference(path_a, path_b, height=4000):
    """Mean absolute difference (0-255) of the top part of two screenshots, at a small size."""
    def load(path):
        with PILImage.open(path) as image:
            top = image.crop((0, 0, image.width, min(image.height, height))).convert('L')
            return top.resize((128, 400))
    return statistics.mean(pixels(ImageChops.difference(load(path_a), load(path_b))))


def yellow(path):
    with PILImage.open(path) as image:
        return sum(1 for r, g, b in pixels(image.convert('RGB')) if r > 230 and g > 200 and b < 140)


def render_page(browser, mode, page, rep, folder):
    row = {'suite': 'rendering', 'mode': mode, 'page': page, 'rep': rep}
    try:
        t0 = time.time()
        try:
            browser.get(browser_modes.PAGES[page])
        except Exception:
            browser.execute_script('window.stop();')
            row['load_timeout'] = True
        time.sleep(2)
        row['visibility'] = browser.execute_script('return document.visibilityState')
        if page == 'social-post':
            deadline = time.time() + 15
            clip = None
            while time.time() < deadline and not clip:
                clip = page_shots.element_clip(browser, browser_modes.POST_SELECTOR, 16)
                time.sleep(0.5)
            row['post_found'] = bool(clip)
            if clip:
                shot = os.path.join(folder, '%s_%s_%d.png' % (mode, page, rep))
                page_shots.wait_for_images(browser, browser_modes.POST_SELECTOR)
                clip = page_shots.element_clip(browser, browser_modes.POST_SELECTOR, 16)
                page_shots.save_png(browser, shot, clip)
                row['shot'] = shot
        else:
            page_shots.scroll_for_lazy_images(browser, 20000)
            row['lazy_images'] = browser.execute_script(
                "const i = Array.from(document.images).filter(x => x.getBoundingClientRect().width > 50);"
                "return [i.filter(x => x.complete && x.naturalWidth > 0).length, i.length];")
            width, height, _ = page_shots.page_size(browser)
            row['page_height'] = height
            shot = os.path.join(folder, '%s_%s_%d.png' % (mode, page, rep))
            page_shots.save_png(browser, shot, {'x': 0, 'y': 0, 'width': width, 'height': min(height, 20000)})
            row['shot'] = shot
            if page == 'article':
                paragraph = browser.execute_script(
                    "return Array.from(document.querySelectorAll('#mw-content-text p')).map(p => p.innerText)"
                    ".find(t => t.split(' ').length > 20) || ''")
                clip = browser.execute_script(page_scripts.FIND_QUOTE_JS, ' '.join(paragraph.split()[3:10]), config.QUOTE_CONTEXT)
                if clip:
                    time.sleep(0.5)
                    quote = os.path.join(folder, '%s_quote_%d.png' % (mode, rep))
                    page_shots.save_png(browser, quote, clip)
                    row['quote_highlighted'] = yellow(quote) > 500
                else:
                    row['quote_highlighted'] = False
        row['seconds'] = round(time.time() - t0, 1)
        if row.get('shot'):
            row['detail'] = round(detail(row['shot']), 1)
    except Exception as e:
        row['error'] = str(e).strip().split('\n')[0][:160]
    row['frontmost_after'] = browser_modes.frontmost()
    return row


def rendering_suite(recorder, reps, profile, folder):
    for rep in range(1, reps + 1):
        order = list(browser_modes.MODES)
        random.shuffle(order)
        for mode in order:
            session = sessions.Session()
            session.start_guard()
            browser = None
            try:
                browser, start_s, before = browser_modes.start(session, mode, profile)
                recorder.add({'suite': 'start', 'mode': mode, 'rep': rep, 'start_s': round(start_s, 2),
                              'frontmost_before': before, 'frontmost_after': browser_modes.frontmost()})
                for page in browser_modes.PAGES:
                    recorder.add(render_page(browser, mode, page, rep, folder))
            except Exception as e:
                recorder.add({'suite': 'start', 'mode': mode, 'rep': rep, 'error': str(e).split('\n')[0][:160]})
            finally:
                if browser is not None:
                    try:
                        browser.quit()
                    except Exception:
                        pass
                session.guard.stop()
            time.sleep(3)


def google_suite(recorder, per_mode, profile, spacing):
    modes = [mode for mode in browser_modes.MODES if mode != 'minimized']
    queries = iter(browser_modes.GOOGLE_QUERIES)
    blocked = False
    pattern = re.compile(r'\["(https://[^"]+\.(?:jpg|jpeg|png|webp|gif)[^"]*?)"', re.I)
    for round_number in range(per_mode):
        order = modes[round_number % len(modes):] + modes[:round_number % len(modes)]  # rotate who goes first
        for mode in order:
            query = next(queries, 'blue flower %d' % round_number)
            row = {'suite': 'google', 'mode': mode, 'round': round_number + 1, 'query': query}
            if blocked:
                row['result'] = 'not run (stopped after a CAPTCHA)'
                recorder.add(row)
                continue
            time.sleep(spacing + random.uniform(0, 4))
            session = sessions.Session()
            session.start_guard()
            browser = None
            try:
                browser, _, _ = browser_modes.start(session, mode, profile)
                url = session.images.build_search_url(query, session.images.build_url_parameters(
                    searches.search_arguments(cli.args_list)), None, None, None, False)
                t0 = time.time()
                if session.images.open_search_page(browser, url, False, 0):
                    session.images.scroll_results(browser, lambda b: len(set(pattern.findall(b.page_source))) >= 30)
                    row['result'] = len(session.images._get_candidates(browser.page_source))
                else:
                    row['result'] = 'CAPTCHA'
                    blocked = True
                row['seconds'] = round(time.time() - t0, 1)
                row['says_headless'] = 'Headless' in browser.execute_script('return navigator.userAgent')
            except Exception as e:
                row['error'] = str(e).split('\n')[0][:160]
            finally:
                if browser is not None:
                    try:
                        browser.quit()
                    except Exception:
                        pass
                session.guard.stop()
            recorder.add(row)
