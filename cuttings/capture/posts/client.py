"""Each link is opened in Chrome; by default only the post is captured, cropped from the page.
Sites that show posts only to logged-in visitors need a login: run once with --show_browser
--chrome_profile <folder>, log in in that window, and keep using the same profile."""

import json
import os
import re
import time

from urllib.parse import urlparse

from cuttings.capture import blocking, cookie_banners, page_shots
from cuttings.capture.posts import cli, scripts
from cuttings.search.images.client import ImageSearch


class PageCapture:
    def __init__(self):
        self.images = ImageSearch()  # browser start-up and file name helpers
        self.browser = None

    def post_selector(self, url):
        host = (urlparse(url).hostname or '').lower()
        for pattern, selector in scripts.POST_SELECTORS:
            if re.search(pattern, host):
                return selector
        return None

    def read_urls(self, arguments):
        urls = list(arguments['urls'] or [])
        if arguments['urls_file']:
            with open(arguments['urls_file']) as f:
                urls += [line.strip() for line in f if line.strip() and not line.strip().startswith('#')]
        return [u if '://' in u else 'https://' + u for u in urls]

    def file_name(self, number, url, title):
        parsed = urlparse(url)
        site = (parsed.hostname or 'page').lower()
        if site.startswith('www.'):
            site = site[4:]
        label = title or parsed.path.strip('/').replace('/', ' ') or site
        name = self.images.sanitize_filename(site + ' - ' + label) or 'page'
        while len(name.encode('utf-8')) > 140:
            name = name[:-1]
        return '%d.%s.png' % (number, name.rstrip('. '))

    @staticmethod
    def day_forms(day):
        """How sites write a day as text: '19 Nov', 'Nov 19', 'Nov 19, 2026', '19 Nov 2026'."""
        if not day:
            return []
        import datetime
        date = datetime.date.fromisoformat(day)
        month, full = date.strftime('%b'), date.strftime('%B')
        forms = []
        for name in (month, full):
            forms += ['%d %s' % (date.day, name), '%s %d' % (name, date.day),
                      '%s %d, %d' % (name, date.day, date.year), '%d %s %d' % (date.day, name, date.year)]
        return forms

    def find_post(self, selector, contains, day, timeout):
        """Scroll down until the post with these words / from this day is on the page; marks it and
        returns the selector for it, or None. Posts cut short ("Show more") are checked on their own
        page, where the whole text is shown; the capture is then taken there."""
        if not self.wait_for(selector, timeout):
            return None
        forms, last, shortened = self.day_forms(day), None, []
        for _ in range(scripts.MAX_POST_SCROLLS):
            if self.browser.execute_script(scripts.FIND_POST_JS, selector, contains or '', day or '', forms):
                # cut short ("Show more")? its own page shows all of it
                own = self.browser.execute_script(scripts.SHORTENED_POSTS_JS, '[data-cuttings-post="1"]', '', [])
                if own:
                    self.browser.get(own[0])
                    time.sleep(2)
                    if self.wait_for(selector, timeout) and \
                            self.browser.execute_script(scripts.FIND_POST_JS, selector, contains or '', day or '', forms):
                        return '[data-cuttings-post="1"]'
                    self.browser.back()
                    time.sleep(2)
                    self.browser.execute_script(scripts.FIND_POST_JS, selector, contains or '', day or '', forms)
                return '[data-cuttings-post="1"]'
            if contains:
                shortened += [link for link in self.browser.execute_script(scripts.SHORTENED_POSTS_JS, selector, day or '', forms)
                              if link not in shortened]
            position = self.browser.execute_script(
                "window.scrollBy(0, Math.round(innerHeight * 0.9)); return [scrollY, document.documentElement.scrollHeight];")
            if position == last:
                break  # the end of what the site shows
            last = position
            time.sleep(1.5)
        for link in shortened[:5]:
            self.browser.get(link)
            time.sleep(2)
            if self.wait_for(selector, timeout) and \
                    self.browser.execute_script(scripts.FIND_POST_JS, selector, contains or '', day or '', forms):
                return '[data-cuttings-post="1"]'
        return None

    def wait_for(self, selector, timeout):
        deadline = time.time() + timeout
        while time.time() < deadline:
            clip = page_shots.element_clip(self.browser, selector, 0)
            if clip:
                return True
            time.sleep(0.5)
        return False

    # Open one link and save its screenshot into folder, numbered number.
    # Returns (status, message, path).
    def capture(self, url, folder, number, arguments):
        theme = arguments.get('theme')
        if theme in ('light', 'dark'):
            self.browser.execute_cdp_cmd('Emulation.setEmulatedMedia',
                                         {'features': [{'name': 'prefers-color-scheme', 'value': theme}]})
        try:
            with page_shots.phone_view(self.browser, bool(arguments.get('phone')), int(arguments.get('width') or 1280)):
                return self._capture(url, folder, number, arguments)
        finally:
            if theme in ('light', 'dark'):
                try:
                    self.browser.execute_cdp_cmd('Emulation.setEmulatedMedia', {'features': []})
                except Exception:
                    pass

    def _capture(self, url, folder, number, arguments):
        from selenium.common.exceptions import TimeoutException
        self.browser.set_page_load_timeout(int(arguments['page_timeout'] or 30))
        try:
            self.browser.get(url)
        except TimeoutException:
            self.browser.execute_script("window.stop();")
        time.sleep(2)
        title = re.sub(r'\s+', ' ', self.browser.title or '').strip()
        path = os.path.join(folder, self.file_name(number, url, title))
        if arguments.get('phone'):
            path = os.path.splitext(path)[0] + ' (phone)' + os.path.splitext(path)[1]
        choice = arguments.get('cookies') or ('accept' if arguments['accept_cookies'] else None)
        if choice in ('reject', 'accept'):
            clicked = cookie_banners.handle_cookie_banner(self.browser, choice)
            if clicked and not arguments['silent_mode']:
                print('Accepted the cookie banner (%s)' % clicked)
        reason = blocking.page_blocked_reason(self.browser)
        if reason:
            return 'blocked', 'Not saved: %s (%s)' % (reason, url), None
        if blocking.login_overlay_shown(self.browser):
            return 'login_required', 'Not saved: a login prompt covers the page - ' + scripts.LOGIN_HINT, None

        selector = arguments['selector'] or (None if arguments['full_page'] else self.post_selector(url))
        contains, day = arguments.get('contains'), arguments.get('post_date')
        if selector and (contains or day):
            found = self.find_post(selector, contains, day, int(arguments['wait'] or 15))
            if not found:
                wanted = ' and '.join(w for w in ('containing "%s"' % contains if contains else '',
                                                  'from %s' % day if day else '') if w)
                return 'not_found', 'Not saved: no post %s was found on %s after scrolling (%s)' % (
                    wanted, url, scripts.LOGIN_HINT), None
            selector = found
        note = ''
        if selector:
            if self.wait_for(selector, int(arguments['wait'] or 15)):
                self.browser.execute_script(
                    "const el = document.querySelector(arguments[0]); if (el) el.scrollIntoView({block: 'center'});",
                    selector)
                page_shots.wait_for_images(self.browser, selector)
                time.sleep(1)
                clip = page_shots.element_clip(self.browser, selector, int(arguments['padding'] or 0))
                if clip:
                    self.browser.execute_script(scripts.HIDE_LAYERS_JS, selector)    # bars drawn over a long post
                    page_shots.save_png(self.browser, path, clip, arguments.get('scale') or 1)
                    self.browser.execute_script(scripts.SHOW_LAYERS_JS)
                    return 'saved', 'Saved Post ====> %s [%dx%d]' % (
                        (os.path.basename(path),) + tuple(page_shots.png_size(path))), path
            note = ' - the post was not found, saved the whole page instead (%s)' % (
                scripts.LOGIN_HINT if not arguments['selector'] else 'check the --selector')

        max_height = int(arguments['max_height'] or 20000)
        page_shots.scroll_for_lazy_images(self.browser, max_height)
        width = self.browser.execute_script('return window.innerWidth') or int(arguments['width'] or 1280)
        height, full_height = page_shots.capture_whole_page(self.browser, path, width, max_height,
                                                             arguments.get('scale') or 1,
                                                             mobile=bool(arguments.get('phone')))
        if full_height > height:
            note = ' (cut at %d px)' % height + note
        try:
            text_length = len(self.browser.execute_script('return document.body ? document.body.innerText : ""') or '')
            broken = page_shots.broken_capture_reason(path, text_length)
        except Exception:
            broken = None
        if broken:
            return 'broken', 'WARNING: the capture looks broken - %s. Saved for a look: %s [%dx%d]' % (
                (broken, os.path.basename(path)) + tuple(page_shots.png_size(path))), path
        return 'saved', 'Saved Page ====> %s [%dx%d]%s' % (
            (os.path.basename(path),) + tuple(page_shots.png_size(path)) + (note,)), path

    def start_browser(self, arguments):
        browser = self.images.start_browser(arguments['chromedriver'], arguments['show_browser'],
                                            arguments['chrome_profile'], arguments['proxy'],
                                            arguments['language'])
        page_shots.set_screenshot_size(browser, arguments['width'] or 1000)
        return browser

    def download(self, arguments):
        for name in cli.args_list:
            arguments.setdefault(name, None)
        urls = self.read_urls(arguments)
        folder = arguments['output_directory'] or os.path.join('downloads', 'screenshots')
        if not os.path.isdir(folder):
            os.makedirs(folder)
        silent = arguments['silent_mode']

        saved, errors, index = [], 0, []
        number = self.images.next_free_number(folder)
        self.browser = None
        try:
            for url in urls:
                if not silent:
                    print("\n" + url)
                if self.browser is None:
                    self.browser = self.start_browser(arguments)
                entry = {'url': url}
                for attempt in (1, 2):
                    try:
                        status, message, path = self.capture(url, folder, number, arguments)
                        break
                    except Exception as e:
                        gone = re.search(r'invalid session id|session deleted|chrome not reachable|disconnected|'
                                         r'no such window', str(e), re.I)
                        if attempt == 1 and gone:
                            print("Chrome stopped responding; starting it again...")
                            try:
                                self.browser.quit()
                            except Exception:
                                pass
                            self.browser = self.start_browser(arguments)
                            continue
                        status, message, path = 'failed', 'Could not save ' + url + ': ' + str(e).strip().split('\n')[0], None
                        break
                print(message)
                entry['status'] = status
                if status in ('saved', 'broken'):  # a broken capture is kept for a look, and counted as an error
                    entry['file'] = os.path.abspath(path)
                    number += 1
                if status == 'saved':
                    saved.append(entry['file'])
                else:
                    errors += 1
                index.append(entry)
        finally:
            if self.browser is not None:
                self.browser.quit()
                self.browser = None
        self._update_index(folder, index)
        return saved, errors

    # screenshots.json lists every link captured into this folder, with its status and file
    def _update_index(self, folder, entries):
        index_path = os.path.join(folder, 'screenshots.json')
        existing = []
        try:
            with open(index_path) as f:
                existing = json.load(f)
        except (IOError, OSError, ValueError):
            pass
        with open(index_path, 'w') as f:
            json.dump(existing + entries, f, indent=4, ensure_ascii=False)
