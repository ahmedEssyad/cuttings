"""capture_quote: a highlighted passage of a page, checked in the picture."""

import contextlib
import os
import re
import time as _time

from mcp.server.mcpserver import Image
from mcp.server.mcpserver.exceptions import ToolError

from cuttings.capture import blocking, clean_crops, cookie_banners, page_shots
from cuttings.mcp_server import (
    app, browsing, config, failures, formatting, imaging, metadata, page_captures, page_scripts, privacy, safety,
    state)


HIGHLIGHT_RGB = (255, 224, 102)
MIN_HIGHLIGHT_PIXELS = 150


def _highlight_pixels(path):
    """How many pixels of the capture have the highlight colour (glyphs on top of it do not count)."""
    with imaging.open_image(path) as picture:
        rgb = picture.convert('RGB')
        data = rgb.get_flattened_data() if hasattr(rgb, 'get_flattened_data') else rgb.getdata()
        red, green, blue = HIGHLIGHT_RGB
        return sum(1 for r, g, b in data if abs(r - red) <= 20 and abs(g - green) <= 25 and abs(b - blue) <= 35)


def _plain_popup(cover):
    """The text on top of the passage is a pop-up the capture may hide: not a paywall, sign-in gate or check."""
    return not (blocking.paywall_reason(cover) or blocking.signin_gate_reason(cover) or blocking.blocked_reason('', cover))


def _measure_quote(browser):
    """Measure until the position stops changing (images loading above it move the text)."""
    previous = None
    for _ in range(8):
        _time.sleep(0.4)
        current = browser.execute_script(page_scripts.MEASURE_QUOTE_JS, config.QUOTE_CONTEXT)
        if current is None:
            return None
        if previous and all(abs(current[key] - previous[key]) < 2 for key in ('x', 'y', 'width', 'height')):
            return current
        previous = current
    return previous


@app.server.tool(structured_output=False)
def capture_quote(target: str, text: str, cookies: str = 'reject', scale: float | None = None,
                  device: str = 'desktop') -> list:
    """Highlight a short passage on a page (an article id news-... or a URL) and get a crop of it with a
    little context: a citation shot for the video. text: the words as they appear on the page (read_article
    shows them; quote marks, dashes, spaces and capitals may differ). Keep it short - a sentence or two, at
    most 400 characters. cookies: answer to a cookie banner - 'reject' (default), 'accept' or 'ignore'.
    scale: 1-3, how much sharper than the screen (default 2, crisp in a 1920 px video; 3 at phone width).
    device: 'desktop' (default), 'phone' (the passage on the page a phone gets, 430 px wide: it fills a tall
    9:16 frame and stays readable) or 'both' (a pair, each recorded with the other's file).
    The capture is checked (the passage on top and the highlight in the picture) before it is saved in
    the project's screenshots folder; a failed capture is not saved."""
    quote = re.sub(r'\s+', ' ', text or '').strip()
    if len(quote) < 8:
        raise ToolError('Give at least a few words of the passage.')
    if len(quote) > config.MAX_QUOTE_CHARS:
        raise ToolError('Use a short passage (at most %d characters): a sentence or two to cite.' % config.MAX_QUOTE_CHARS)
    if cookies not in ('reject', 'accept', 'ignore'):
        raise ToolError("cookies must be 'reject', 'accept' or 'ignore'")
    record = state.session.result(target)
    url = (record.get('link') or record.get('url') or record.get('page')) if record else target
    safety.check_url(url)
    devices = {'desktop': [False], 'phone': [True], 'both': [False, True]}.get(device)
    if devices is None:
        raise ToolError("device must be 'desktop', 'phone' or 'both'.")
    made = [_capture(url, record, quote, cookies, scale, phone) for phone in devices]
    if len(made) == 2:
        page_captures.pair(made[0][0]['file'], made[1][0]['file'])
    reply = []
    for entry, tidy in made:
        with imaging.open_image(entry['file']) as picture:
            size, shown = picture.size, imaging.jpeg(picture, config.SHOWN_WIDTH)
        flagged = entry.get('do_not_show')
        reply += ['Highlighted the passage on %s (%s%dx%d, checked)\nFile: %s\n%s%s%s' % (
            entry['source_url'], 'phone width, ' if entry['device'] == 'phone' else '', size[0], size[1], entry['file'],
            metadata.source_line(entry), metadata.tidy_line(tidy),
            '\nDo-not-show: the page mentions %s (on the project\'s list)' % ', '.join(flagged) if flagged else ''),
            Image(data=shown, format='jpeg')]
    if len(made) == 2:
        reply[0] += '\nA pair: the desktop capture for wide shapes, the phone one for tall shapes (pair in the manifest).'
    return reply


def shown_already(url):
    """The address when the session's Chrome shows that page already, loaded and not refused (read_article just read
    it): the quote is taken from it, without asking the site for the page again (POLITICO answered 403 to a second
    load minutes after the first), else None."""
    browser = state.session.browser
    try:
        current = browser.current_url if browser is not None else ''
    except Exception:
        return None
    if not current or current.split('#')[0] != url.split('#')[0] or blocking.page_blocked_reason(browser):
        return None
    return state.session.check_landing()


def _capture(url, record, quote, cookies, scale, phone=False):
    """One checked capture of the passage (at phone width when phone): (manifest entry, what was tidied)."""
    popup = None
    with state.session.browser_lock(), contextlib.ExitStack() as view:
        for attempt in (1, 2):
            if phone:      # the page is opened as a phone gets it (again when Chrome was restarted with a window)
                view.close()
                view.enter_context(page_shots.phone_view(state.session.get_browser(url)))
            final_url = (None if phone else shown_already(url)) or browsing.open_page(url)   # a phone page: loaded as one
            if record and record.get('type') == 'news':
                record['link'] = final_url
            browser = state.session.browser
            reason = blocking.page_blocked_reason(browser)
            if (failures.refused(reason) or blocking.login_overlay_shown(browser)) and attempt == 1 and state.session.escalate(final_url):
                continue
            if failures.refused(reason):
                raise state.session.needs_user('The site shows a check or refuses access (%s, %s).' % (reason, final_url))
            if reason:
                raise ToolError('Could not open the page: %s (%s)' % (reason, final_url))
            if cookies != 'ignore':
                cookie_banners.handle_cookie_banner(browser, cookies)
            found = browser.execute_script(page_scripts.FIND_QUOTE_JS, quote)
            if not (found or {}).get('found'):  # text further down may only load while scrolling
                page_shots.scroll_for_lazy_images(browser)
                found = browser.execute_script(page_scripts.FIND_QUOTE_JS, quote)
            if not (found or {}).get('found'):
                gate = blocking.signin_gate_reason(metadata.page_text(browser))
                if gate:
                    raise ToolError('That passage is behind a sign-in gate on %s: the page shows only the start of '
                                    'the article. The user can sign in (a free account) with browser(action="show"), then try '
                                    'again.' % final_url)
                if found and found.get('count'):
                    raise ToolError('That passage is only in a hidden part of %s (not shown on the page).' % final_url)
                raise ToolError('That passage was not found on %s. Use the words exactly as they appear on the page '
                                '(read_article shows them); a shorter, distinctive phrase works best.' % final_url)
            area = _measure_quote(browser)
            if area and area.get('covered') and _plain_popup(area['covered']) and page_scripts.hide_overlays(browser):
                # a notice or pop-up (not a paywall, gate or check): hidden for the capture, as banners are -
                # never answered (LA Times' terms notice has only CONTINUE, which agrees to its terms)
                popup = area['covered']
                area = _measure_quote(browser)
            if area and area.get('covered'):
                # something is on top of the article: a bot wall, a paywall or a pop-up
                cover = area['covered']
                paywall = blocking.paywall_reason(cover)
                gate = blocking.signin_gate_reason(cover)
                why = (blocking.blocked_reason('', cover)
                       or (gate and 'a sign-in gate covers the article (the user can sign in, with a free account, '
                                    'with browser(action="show"))')
                       or (paywall and 'a subscription or login prompt covers the article (the user can log in '
                                       'with browser(action="show") if they have a subscription)')
                       or 'a pop-up covers the passage')
                if attempt == 1 and 'subscription' not in why and 'sign-in' not in why and state.session.escalate(final_url):
                    continue
                if 'bot check' in why or 'denied' in why:
                    raise state.session.needs_user('A check covers the page (%s).' % final_url)
                raise ToolError('Not captured: %s on %s ("%s").' % (why, final_url, formatting.short(cover, 100)))
            break
        if not area:
            raise ToolError('Not captured: the passage could not be measured on %s.' % final_url)
        scale = min(3.0, max(1.0, float(scale))) if scale else (page_shots.PHONE_SCALE if phone else 2.0)
        meta = metadata.page_meta(browser)
        flagged = privacy.flags(quote, meta.get('page_title'), metadata.page_text(browser))
        folder = state.session.project_dir('screenshots')
        number = state.session.next_number(folder)
        name = '%d.quote - %s - %s%s.png' % (
            number, safety.host_of(final_url),
            formatting.shorten(state.session.images.sanitize_filename(quote), 40) or 'quote', ' (phone)' if phone else '')
        path = os.path.join(folder, name)
        try:
            hidden = page_scripts.hide_overlays(browser)
            if hidden:
                area = _measure_quote(browser) or area
            # ads and their labels, share buttons, menus and cookie text inside the crop are hidden, and the
            # crop holds whole lines only
            area, tidy = clean_crops.tidy_crop(browser, area)
            for check in (1, 2):
                page_shots.save_png(browser, path, area, scale)
                if _highlight_pixels(path) >= MIN_HIGHLIGHT_PIXELS:
                    break
                state.session.images.remove_file(path)
                if check == 2:
                    state.session.release_number(folder, number)
                    raise ToolError('Not captured: the highlighted passage did not show up in the picture of %s '
                                    '(the page may have moved or something covers it).' % final_url)
                area = _measure_quote(browser) or area  # measure again and retry once
                area, tidy = clean_crops.tidy_crop(browser, area)
        finally:
            try:
                browser.execute_script("if (window.CSS && CSS.highlights) CSS.highlights.delete('cuttings-quote');")
                browser.execute_script(clean_crops.RESTORE_TIDY_JS)
                browser.execute_script(page_scripts.RESTORE_OVERLAYS_JS)
            except Exception:
                pass
    entry = {'type': 'quote', 'file': path, 'source_url': final_url, 'quote': quote, 'scale': scale,
             'device': 'phone' if phone else 'desktop',
             'license_hint': 'short quotation of a third-party page - cite the source', 'do_not_show': flagged or None}
    entry.update((key, value) for key, value in meta.items() if value)
    entry.update(metadata.source_fields(meta, final_url))
    state.session.add_to_manifest(entry)
    if popup:
        tidy = dict(tidy or {}, popup=popup)
    return entry, tidy
