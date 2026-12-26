"""Downloading the videos found with yt-dlp, with its refusal ladder."""

import json
import os
import re
import shutil
import time

from cuttings.search.videos import cli, client


def _minutes(seconds):
    return '%dm%02d' % divmod(int(seconds), 60)


class _Said(object):
    """What yt-dlp says while it works (in place of the terminal): kept to tell why no file was written."""

    def __init__(self):
        self.too_large, self.last = None, None

    def debug(self, message):
        found = re.search(r'larger than max-filesize \((\d+) bytes > (\d+) bytes\)', message)
        if found:
            self.too_large = (int(found.group(1)) / 1e6, int(found.group(2)) / 1e6)

    info = debug

    def warning(self, message):
        self.last = re.sub(r'\x1b\[[0-9;]*m', '', message).strip()[:200]

    error = warning


class VideoDownloadMixin:
    """Downloading the videos found with yt-dlp, with its refusal ladder."""

    # title: name for the file (Google's title of the result); sites' own titles can be
    # "1.8K views · 92 reactions | ..." or "Video by cnbc"
    # max_filesize: bytes; larger videos are skipped
    # progress_hook: called with yt-dlp's progress dicts; raising from it stops the download
    # part: (start, end) in seconds (end None: to the end): only that part is fetched, without re-encoding
    # before(info, ydl): called once the site's formats are chosen and before any byte is fetched; a text
    # it returns refuses the download (status 'refused', the text as message)
    def download_video(self, url, folder, number, max_height=720, proxy=None, title=None, max_filesize=None,
                       progress_hook=None, cookie_provider=None, part=None, before=None):
        """Download one video with yt-dlp. When YouTube refuses (HTTP 403), other player clients are tried;
        if it still refuses or asks to "confirm you're not a bot", cookie_provider() may give a cookies file
        (Netscape format) for one more try. That file is deleted afterwards. Returns (status, message, path):
        'success', 'fail', 'refused' (by before) or 'too_large' (a file over max_filesize, found while
        fetching: the site had not said its size)."""
        try:
            import yt_dlp
        except ImportError:
            return 'fail', ("yt-dlp is not installed, so videos cannot be downloaded. Install it with:\n"
                            "    pip install cuttings\n"
                            "or use --links_only to just save the links."), None

        height = int(max_height or 720)
        if shutil.which('ffmpeg'):
            # best quality: separate video and audio streams, joined by ffmpeg
            video_format = 'bv*+ba/b'
        else:
            # without ffmpeg only files that already contain both video and audio can be used
            video_format = 'b[vcodec!=none][acodec!=none]/b'

        name = '%(title).80B'
        if title:
            name = self.images.sanitize_filename(title).replace('%', '%%')
            while len(name.encode('utf-8')) > 80:
                name = name[:-1]
        if part:
            name += ' (%s-%s)' % (_minutes(part[0] or 0), _minutes(part[1]) if part[1] is not None else 'end')
        options = {
            'format': video_format,
            # the best quality up to max_height, measured on the shorter side ("360p" means
            # 640x360 for a normal video and 360x640 for a vertical short); if a site has
            # nothing that small, the smallest version it has
            'format_sort': ['res:%d' % height],
            'merge_output_format': 'mp4',
            'outtmpl': os.path.join(folder, '%d.%s [%%(id)s].%%(ext)s' % (number, name)),
            'windowsfilenames': True,
            'noplaylist': True,
            'quiet': True,
            'no_warnings': True,
            'noprogress': True,
            # videos sent in pieces (HLS/DASH: X, Vimeo, news sites): 4 pieces at a time (measured on a
            # 20 MB stream: 5.0 s -> 3.1 s; more when each piece waits longer)
            'concurrent_fragment_downloads': 4,
        }
        if proxy:
            options['proxy'] = proxy if '://' in proxy else 'http://' + proxy
        if max_filesize:
            options['max_filesize'] = int(max_filesize)
        if progress_hook:
            options['progress_hooks'] = [progress_hook]
        if part:
            # ffmpeg fetches only the part and copies it as it is (no re-encoding): the file starts at the
            # asked time and has the asked length (measured: 20 s of a 1 h 50 video in 25 s)
            options['download_ranges'] = yt_dlp.utils.download_range_func(
                None, [(float(part[0] or 0), float(part[1]) if part[1] is not None else float('inf'))])
        said, refused, current = _Said(), {}, {}
        options['logger'] = said
        if before:
            def chosen(info, *, incomplete=False):
                if not incomplete and not refused:
                    why = before(info, current.get('ydl'))
                    if why:
                        refused['why'] = why
                return refused.get('why')
            options['match_filter'] = chosen
        tried_clients = tried_cookies = False
        cookie_file = None
        try:
            while True:
                try:
                    with yt_dlp.YoutubeDL(options) as ydl:
                        current['ydl'] = ydl
                        info = ydl.extract_info(url, download=True) or {}
                        if refused:
                            return 'refused', refused['why'], None
                        downloads = info.get('requested_downloads') or [{}]
                        path = downloads[0].get('filepath') or ydl.prepare_filename(info)
                    # yt-dlp skips a video over max_filesize without raising: only a file on disk is a success
                    if not os.path.isfile(path):
                        if said.too_large:
                            return 'too_large', ('Could not download %s: a file of it is %.0f MB, over the limit of '
                                                 '%.0f MB (the site had not said its size)' % ((url,) + said.too_large)), None
                        return 'fail', 'Could not download %s: no file was written%s' % (
                            url, ' (the site said: %s)' % said.last if said.last else ''), None
                    self.last_info = info
                    return 'success', 'Completed Video ====> %s%s' % (
                        os.path.basename(path), ' (with the cookies of the tool\'s Chrome)' if cookie_file else ''), \
                        os.path.abspath(path)
                except Exception as e:
                    message = re.sub(r'\x1b\[[0-9;]*m', '', str(e))  # drop terminal colour codes
                    # ffmpeg (parts of a video) exits with the low byte of its error: every HTTP error
                    # (AVERROR_HTTP_*, tagged 0xF8) gives 8 - the site refused the stream it was given
                    stream_refused = bool(re.search(r'ffmpeg exited with code 8\b', message))
                    forbidden = '403' in message or 'Forbidden' in message or stream_refused
                    bot_check = re.search(r"not a bot|sign in to confirm|requires? authentication|log ?in to|logged.in"
                                          r"|registered users|use --cookies", message, re.I)
                    if forbidden and not tried_clients and 'extractor_args' not in options:
                        # another YouTube player client often gets past a 403
                        tried_clients = True
                        options['extractor_args'] = {'youtube': {'player_client': client.YOUTUBE_RETRY_CLIENTS}}
                        continue
                    if (forbidden or bot_check) and cookie_provider and not tried_cookies:
                        tried_cookies = True
                        try:
                            cookie_file = cookie_provider()
                        except Exception:
                            cookie_file = None
                        if cookie_file:
                            # the default clients use cookies (some of the retry clients cannot)
                            options.pop('extractor_args', None)
                            options['cookiefile'] = cookie_file
                            continue
                    if stream_refused:
                        tried = [w for w, done in (('other players', tried_clients), ('cookies', cookie_file)) if done]
                        message = ('the site refused the video stream while the part was fetched (ffmpeg got an HTTP '
                                   'error%s). Usually passing: try again in a minute, or download the whole video and '
                                   'cut the part from it' % ('; tried again with %s' % ' and '.join(tried) if tried else ''))
                    return 'fail', 'Could not download %s: %s%s' % (url, message, client.yt_dlp_update_hint()), None
        finally:
            if cookie_file:
                shutil.rmtree(os.path.dirname(cookie_file), ignore_errors=True)

    def download(self, arguments):
        for name in cli.args_list:
            arguments.setdefault(name, None)
        if not arguments['keywords']:
            raise ValueError('keywords is a required argument')

        limit = int(arguments['limit'] or 10)
        main_directory = arguments['output_directory'] or 'downloads'
        silent = arguments['silent_mode']
        keywords = [k.strip() for k in arguments['keywords'].split(',') if k.strip()]

        paths = {}
        total_errors = 0
        browser = None
        try:
            for keyword in keywords:
                if browser is None:  # one Chrome window for every keyword
                    browser = self.images.start_browser(arguments['chromedriver'], arguments['show_browser'],
                                                        arguments['chrome_profile'], arguments['proxy'],
                                            arguments['language'])
                errors = self._search_and_download(keyword, limit, main_directory, arguments, paths, browser)
                total_errors += errors
        finally:
            if browser is not None:
                browser.quit()
        return paths, total_errors

    # Search one keyword and download its videos; returns the number of errors
    def _search_and_download(self, keyword, limit, main_directory, arguments, paths, browser):
        silent = arguments['silent_mode']
        total_errors = 0
        print("\nSearching Google Videos for: " + keyword)
        results = self.search(keyword, limit, arguments, browser)
        if not results:
            print("No videos found.")
            paths[keyword] = []
            return total_errors
        if len(results) < limit and not silent:
            print("Only %d videos were found for this search." % len(results))

        folder = os.path.join(main_directory, self.images.sanitize_filename(keyword))
        if not os.path.isdir(folder):
            os.makedirs(folder)

        keyword_paths = []
        for number, result in enumerate(results, 1):
            if not silent:
                print("%d. %s [%s] %s" % (number, result['title'], result['duration'] or '?', result['url']))
            if arguments['links_only']:
                continue
            status, message, path = self.download_video(result['url'], folder, number, arguments['max_height'],
                                                         arguments['proxy'], result['title'])
            print(message)
            result['file'] = path
            if status == 'success':
                keyword_paths.append(path)
            else:
                total_errors += 1
                if 'yt-dlp is not installed' in message:
                    break
            if arguments['delay']:
                time.sleep(float(arguments['delay']))

        # the list of results (title, link, site, duration, file) is saved next to the videos
        with open(os.path.join(folder, 'videos.json'), 'w') as f:
            json.dump(results, f, indent=4)
        if arguments['links_only']:
            print("Links saved to " + os.path.join(folder, 'videos.json'))
        paths[keyword] = keyword_paths
        return total_errors
