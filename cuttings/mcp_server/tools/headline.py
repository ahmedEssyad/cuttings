"""headline_card."""

import os
import re
import time as _time

from mcp.server.mcpserver import Image
from mcp.server.mcpserver.exceptions import ToolError

from cuttings.capture import (
    blocking, clean_crops, cookie_banners, headline as headlines, page_shots)
from cuttings.mcp_server import (
    app, browsing, config, failures, formatting, imaging, metadata, page_scripts, privacy, safety, state)
from cuttings.media import timed_words


# ------------------------------------------------------------------ headline cards and stock prices
HEADLINE_LOOKS = ('page', 'card')


def _save_card(browser, page_html, path, scale):
    import base64
    browser.get('data:text/html;charset=utf-8;base64,' + base64.b64encode(page_html.encode('utf-8')).decode('ascii'))
    _time.sleep(0.4)
    clip = page_shots.element_clip(browser, '#card', 0)
    if not clip:
        raise ToolError('Could not lay out the card.')
    page_shots.save_png(browser, path, clip, scale)


def _consent_instead(browser, parts, expected=None):
    """Why the 'headline' found is a cookie/consent notice (as read_article decides), or None."""
    if blocking.consent_heading(parts.get('headline'), ' '.join([parts.get('kicker') or '', parts.get('dek') or ''])):
        return 'a cookie consent notice ("%s") covers the page' % formatting.short(parts.get('headline'), 80)
    try:
        page_text = browser.execute_script('return document.body ? document.body.innerText : ""') or ''
    except Exception:
        page_text = ''
    if isinstance(page_text, str) and blocking.is_consent_text(page_text):
        status, _ = browsing.article_status(expected or parts.get('headline'), page_text)
        if status == 'consent' and (not expected or len(formatting.words(expected) & formatting.words(parts.get('headline'))) < 2):
            return 'the page shows a cookie consent notice'
    return None


@app.server.tool(structured_output=False)
def headline_card(target: str, look: str = 'page', cookies: str = 'reject', scale: float = 2) -> list:
    """The headline shot of an article (an id news-... or a URL), in a light and a dark version, at 2x.
    look='page' (default): the article's own header - kicker, headline, byline and date - cropped from the
    page with ads, navigation, banners and share buttons hidden; the dark version uses the site's own dark
    mode, when it has one. look='card': a clean neutral card with the page's own words (site and date,
    headline, byline, address) in light and dark - works for any site and does not imitate its design.
    Paywalls and bot checks are never hidden. Saved in screenshots/ and recorded in the manifest."""
    look = (look or 'page').strip().lower()
    if look not in HEADLINE_LOOKS:
        raise ToolError("look must be 'page' or 'card'.")
    if cookies not in ('reject', 'accept', 'ignore'):
        raise ToolError("cookies must be 'reject', 'accept' or 'ignore'")
    scale = min(3.0, max(1.0, float(scale or 1)))
    record = state.session.result(target)
    url = (record.get('link') or record.get('url') or record.get('page')) if record else target
    safety.check_url(url)
    saved, notes, tidy = [], [], {}
    with state.session.browser_lock():
        for attempt in (1, 2):
            final_url = browsing.open_page(url)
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
                _time.sleep(0.5)
            parts = browser.execute_script(headlines.HEADLINE_JS) or {}
            if not parts.get('found'):
                raise ToolError('No headline found on %s (is it an article page?).' % final_url)
            consent = _consent_instead(browser, parts, (record or {}).get('title'))
            if consent:
                raise ToolError('Not captured: %s on %s, not the article\'s headline. %s' % (
                    consent, final_url, "Try again with cookies='accept', or the user can answer the notice with "
                    'browser(action="show").' if cookies == 'reject' else 'The user can answer the notice with browser(action="show").'))
            cover = browser.execute_script(headlines.HEADLINE_COVER_JS) if look == 'page' else None
            why = (blocking.paywall_reason(cover) and 'a subscription or login prompt') or \
                blocking.blocked_reason('', cover or '') if cover else None
            if why and 'subscription' not in why and attempt == 1 and state.session.escalate(final_url):
                continue
            if why and ('bot check' in why or 'denied' in why):
                raise state.session.needs_user('A check covers the page (%s).' % final_url)
            if why:
                raise ToolError('Not captured: %s covers the headline on %s. look="card" sets the headline '
                                'from the page\'s text instead.' % (why, final_url))
            break
        meta = metadata.page_meta(browser)
        date = headlines.nice_date(meta.get('published') or parts.get('datetime')) or parts.get('date') or ''
        byline = headlines.clean_byline(parts.get('byline'), parts.get('date'), meta.get('author'))
        site = meta.get('site') or safety.host_of(final_url)
        flagged = privacy.flags(parts['headline'], byline, parts.get('dek'))
        folder = state.session.project_dir('screenshots')
        number = state.session.next_number(folder)
        stem = '%d.%s - %s - %s' % (number, look == 'page' and 'headline' or 'card', safety.host_of(final_url),
                                    formatting.shorten(state.session.images.sanitize_filename(parts['headline']), 40) or 'headline')
        try:
            if look == 'page':
                page_scripts.hide_overlays(browser)
                browser.execute_script(headlines.HIDE_CLUTTER_JS, parts['clip'])
                clip, tidy = clean_crops.tidy_crop(browser, parts['clip'])
                light = os.path.join(folder, stem + ' (light).png')
                page_shots.save_png(browser, light, clip, scale)
                saved.append(('light', light))
                # the site's own dark mode, if it has one
                browser.execute_cdp_cmd('Emulation.setEmulatedMedia', {'features': [{'name': 'prefers-color-scheme', 'value': 'dark'}]})
                _time.sleep(0.8)
                dark_parts = browser.execute_script(headlines.HEADLINE_JS) or {}
                if dark_parts.get('found') and headlines.luminance(parts.get('background')) > 0.5 \
                        and headlines.luminance(dark_parts.get('background')) < 0.35:
                    page_scripts.hide_overlays(browser)
                    browser.execute_script(headlines.HIDE_CLUTTER_JS, dark_parts['clip'])
                    dark_clip, _ = clean_crops.tidy_crop(browser, dark_parts['clip'])
                    dark = os.path.join(folder, stem + ' (dark).png')
                    page_shots.save_png(browser, dark, dark_clip, scale)
                    saved.append(('dark', dark))
                else:
                    notes.append('%s has no dark mode: only the light version; look="card" gives both.' % site)
            else:
                for theme in ('light', 'dark'):
                    path = os.path.join(folder, stem + ' (%s).png' % theme)
                    _save_card(browser, headlines.card_html(site, date, parts['headline'], byline, safety.host_of(final_url),
                                                            theme, parts.get('lang') or ''), path, scale)
                    saved.append((theme, path))
        except ToolError:
            for _, path in saved:
                state.session.images.remove_file(path)
            state.session.release_number(folder, number)
            raise
        finally:
            try:
                if look == 'page':
                    browser.execute_cdp_cmd('Emulation.setEmulatedMedia', {'features': []})
                    browser.execute_script(headlines.RESTORE_CLUTTER_JS)
                    browser.execute_script(clean_crops.RESTORE_TIDY_JS)
                    browser.execute_script(page_scripts.RESTORE_OVERLAYS_JS)
            except Exception:
                pass
    if not meta.get('author') and byline:
        meta['author'] = re.sub(r'^(by|par|von|por)\s+', '', byline, flags=re.I).strip()
    if not meta.get('published') and parts.get('datetime'):
        meta['published'] = str(parts['datetime'])[:10]
    source = metadata.source_fields(dict(meta, site=site), final_url)
    for theme, path in saved:
        entry = {'type': 'headline', 'file': path, 'source_url': final_url, 'look': look, 'theme': theme,
                 'page_title': parts['headline'], 'byline': byline, 'site': site, 'published': meta.get('published'),
                 'author': meta.get('author'), 'scale': scale, 'do_not_show': flagged or None,
                 'license_hint': ('screenshot of a third-party page - check before use' if look == 'page' else
                                  'headline quoted from the page - cite the source')}
        entry.update(source)
        state.session.add_to_manifest(dict((k, v) for k, v in entry.items() if v not in (None, '')))
    notes_lines = []
    if meta.get('page_title') and timed_words.fold(meta['page_title']) != timed_words.fold(parts['headline']) \
            and timed_words.fold(parts['headline']) not in timed_words.fold(meta['page_title']):
        notes_lines.append('Sharing title (og:title) differs: "%s" - this %s uses the headline shown on the page; '
                           'sites often share and update headlines differently' % (formatting.short(meta['page_title'], 200), look))
    shown_date = parts.get('date') or ''
    if meta.get('published') and shown_date and headlines.nice_date(meta['published']) not in shown_date:
        notes_lines.append('Date: %s is the publication date in the page\'s metadata; the page shows "%s"'
                           % (headlines.nice_date(meta['published']), formatting.short(shown_date, 80)))
    lines = ['Headline %s of %s' % ('crop' if look == 'page' else 'card', final_url),
             'Kicker: %s%s' % (site, ' \u00b7 ' + date if date else '') + (' (page kicker: %s)' % parts['kicker'] if parts.get('kicker') else ''),
             'Headline: %s' % formatting.short(parts['headline'], 300), 'Byline: %s' % (byline or '(none found)')]
    lines.append(metadata.source_line(source) + metadata.tidy_line(tidy))
    if look == 'page' and parts.get('apart'):
        notes_lines.append('Left out of the crop: the %s - far from the headline on this page (a picture or space between '
                           'them), so the crop has no empty middle; the date and author stay in the source tag. '
                           'look="card" sets them together' % ' and '.join(parts['apart']))
    lines += ['%s: %s' % (theme.capitalize(), path) for theme, path in saved] + notes + notes_lines
    if flagged:
        lines.append('Do-not-show: the headline mentions %s (on the project\'s list)' % ', '.join(flagged))
    content = ['\n'.join(lines)]
    for _, path in saved:
        with imaging.open_image(path) as picture:
            content.append(Image(data=imaging.jpeg(picture, config.SHOWN_WIDTH), format='jpeg'))
    return content
