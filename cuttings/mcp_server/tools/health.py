"""health_check."""

import datetime
import os
import re
import shutil
import time as _time

from mcp.server.mcpserver.exceptions import ToolError

from cuttings.browser import chrome_profile, google_chrome, google_keeper
from cuttings.mcp_server import app, browsing, reliability as health_lib, state, versions
from cuttings.media import whisper
from cuttings.research import stocks, wiki


# ------------------------------------------------------------------ health
def _health_checks():
    from cuttings.search.videos.client import yt_dlp_age_days

    def chrome():
        if not shutil.which('google-chrome') and not os.path.exists('/Applications/Google Chrome.app'):
            return 'down', 'Google Chrome is not installed'
        if state.session.browser is not None:
            return 'ok', 'running (%s)%s' % ('window' if state.session.browser_visible else 'hidden',
                                              '; on a copy of the profile' if state.session.profile_copy else '')
        owner = chrome_profile.lock_owner(state.session.chrome_profile)
        if owner:
            return 'ok', '%s: this session uses a copy (logins as of the copy)' % chrome_profile.in_use_message(
                state.session.chrome_profile, owner)
        return 'ok', 'installed; the profile is free'

    def chrome_start():
        with state.session.browser_lock():
            state.session.get_browser()
        return 'ok', 'starts (%s)' % ('on a copy of the profile' if state.session.profile_copy else 'on the shared profile')

    def google():
        # no request to Google: the lane says whether it may be asked (a CAPTCHA waiting, a cool-down)
        lane_state, now = state.session.lane.state(), _time.time()
        if lane_state.get('captcha_since'):
            return 'down', 'a CAPTCHA waits for the user (session_status; browser(action="show", google=True) shows it)'
        if lane_state.get('paused_until', 0) > now:
            return 'down', 'paused until %s: %s' % (_time.strftime('%H:%M', _time.localtime(lane_state['paused_until'])),
                                                   lane_state.get('paused_reason'))
        if state.session.google is not None:        # still no request to Google: can its browser's guard start
            problem = google_keeper.start_problem(google_chrome.PACKAGE_PARENT)
            if problem:
                return 'down', 'the Google browser\'s guard cannot start: %s%s' % (
                    problem[:200], '. ' + versions.stale().capitalize() if versions.stale() else '')
        response = state.session.images.open_url('https://connectivitycheck.gstatic.com/generate_204', None, 10, retries=0)
        if response.status not in (200, 204):
            return 'down', 'the network does not reach Google (HTTP %s)' % response.status
        return ('degraded' if lane_state.get('slow_until', 0) > now else 'ok'), state.session.lane.summary()

    def google_search():
        url = state.session.images.build_search_url('test', '', None, None, None, False)
        try:
            count = state.session.google_page(url, lambda browser: len(re.findall(
                r'\["https://[^"]+\.(?:jpg|jpeg|png|webp)', browser.page_source, re.I)), tool='health_check')
        except ToolError as e:
            return 'down', str(e)[:200]
        return ('ok', '%d pictures on a results page' % count) if count else ('degraded', 'a results page with no pictures')

    def commons():
        data = browsing.fetch_json(wiki.search_url('bridge', limit=1))     # its search, not only the API
        if wiki.busy(data):
            return 'degraded', 'the API answers, but its search says it is too busy now (search_commons retries)'
        return ('ok', 'search answers') if (data.get('query') or {}).get('pages') else ('down', 'unexpected answer')

    def wikidata():
        data = browsing.fetch_json(wiki.entity_search_url('Intel'))
        return ('ok', 'API answers') if data.get('search') else ('down', 'unexpected answer')

    def yahoo():
        data = browsing.fetch_json(stocks.chart_url('^GSPC', '1d', '5m'))
        meta, rows = stocks.parse_chart(data)
        return 'ok', 'prices answer (S&P 500, %d bars today)' % len(rows)

    def picture_downloads():
        status, message, temp = state.session.images.fetch_to_file('https://www.google.com/favicon.ico',
                                                             state.session.project_dir('.cache'), socket_timeout=10, retries=0)
        state.session.images.remove_file(temp)
        return ('ok', 'a test picture downloads') if status == 'success' else ('down', message)

    def videos():
        try:
            import yt_dlp  # noqa: F401
        except ImportError:
            return 'down', 'yt-dlp is not installed'
        if not shutil.which('ffmpeg'):
            return 'degraded', 'ffmpeg missing: only single-file videos, no clips or frames'
        age = yt_dlp_age_days()
        if age is not None and age > 30:
            return 'degraded', 'yt-dlp is %d days old (run the Cuttings install command again to update it): sites change often' % age
        return 'ok', 'yt-dlp and ffmpeg present'

    def video_info():
        import yt_dlp
        with yt_dlp.YoutubeDL({'quiet': True, 'no_warnings': True, 'proxy': state.session.download_proxy()}) as ydl:
            info = ydl.extract_info('https://www.youtube.com/watch?v=jNQXAC9IVRw', download=False)
        return ('ok', 'YouTube answers (%d formats)' % len(info.get('formats') or [])) if info.get('formats') \
            else ('down', 'YouTube gave no formats')

    def guard():
        if state.session.guard is not None:
            return 'ok', 'on (%d connections, %d refused recently)' % (state.session.guard.connections, len(state.session.guard.blocked))
        return 'degraded', state.session.guard_note or 'not started'

    def text_reader():
        try:
            folder = os.path.expanduser('~/.cuttings/bin')
            built = any(n.startswith('cuttings-ocr-') for n in os.listdir(folder)) if os.path.isdir(folder) else False
        except OSError:
            built = False
        if built:
            return 'ok', 'the Mac text reader is ready'
        if shutil.which('swiftc') and os.path.exists('/System/Library/Frameworks/Vision.framework'):
            return 'ok', 'the Mac text reader is built on first use (~4 s)'
        return 'down', 'needs macOS with the Xcode command line tools: check_assets reads no text in pictures'

    def transcribe():
        if not whisper.find_whisper():
            return 'down', 'whisper.cpp (whisper-cli) is not installed'
        if not whisper.find_model():
            return 'down', 'no whisper model found (CUTTINGS_WHISPER_MODEL)'
        return 'ok', 'whisper.cpp and a model found'

    def disk():
        free = shutil.disk_usage(state.session.projects if os.path.isdir(state.session.projects) else os.path.expanduser('~')).free
        return ('ok' if free > 5e9 else 'degraded' if free > 1e9 else 'down', '%.0f GB free' % (free / 1e9))

    def this_server():
        old = versions.stale()
        return ('degraded', old[0].upper() + old[1:]) if old else ('ok', 'runs the installed version (%s)' % versions.RUNNING)

    return [
        health_lib.Check('This connection', 'new tools are missing, and any tool may fail', this_server),
        health_lib.Check('Chrome', 'every Google search, screenshots, read_article, capture_quote, headline_card', chrome),
        health_lib.Check('Chrome start', 'the same', chrome_start, deep=True),
        health_lib.Check('Google', 'search_images, search_videos, search_news, cross_check', google),
        health_lib.Check('Google search', 'search_images, search_videos, search_news', google_search, deep=True),
        health_lib.Check('Wikimedia Commons', 'search_commons, get_logo, brand_palette', commons),
        health_lib.Check('Wikidata', 'get_logo, profile add_entity, official_media, brand_palette', wikidata),
        health_lib.Check('Yahoo Finance', 'stock_series, data_pack', yahoo),
        health_lib.Check('Picture downloads', 'download of pictures', picture_downloads),
        health_lib.Check('Video downloads', 'download of videos, cut_clip, video_frames', videos),
        health_lib.Check('YouTube', 'download of YouTube videos, official_media videos', video_info, deep=True),
        health_lib.Check('Traffic guard', 'safety of every connection', guard),
        health_lib.Check('Text in pictures', 'check_assets (reading text)', text_reader),
        health_lib.Check('Transcribe', 'transcribe, find_moment', transcribe),
        health_lib.Check('Disk', 'downloads', disk),
    ]


def run_health(deep=False):
    results = health_lib.run_checks(_health_checks(), deep=deep, timeout=40 if deep else 20)
    state.session.health = (datetime.datetime.now().strftime('%H:%M'), results, deep)
    return results


@app.server.tool(structured_output=False)
def health_check(deep: bool = False) -> str:
    """Which capabilities work right now and which do not, with the reason and what each affects - call it
    at the start of a session and plan around anything down. deep=True also starts Chrome, opens a Google
    results page (finds a CAPTCHA) and asks YouTube for a video's formats (about 10-20 s)."""
    results = run_health(deep)
    text = health_lib.report(results, '%s (%s)' % (state.session.health[0], 'deep' if deep else 'quick'))
    if state.session.orphans_closed:
        text += '\nClosed at start: %d Chrome%s left behind by an earlier server.' % (
            len(state.session.orphans_closed), '' if len(state.session.orphans_closed) == 1 else 's')
    return text
