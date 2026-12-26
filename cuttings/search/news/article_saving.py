"""Saving each article: opening it, the full-page capture, the record."""

import json
import os
import re
import time

from cuttings.capture import blocking, cookie_banners, page_shots
from cuttings.search.news import cli, client


class ArticleSavingMixin:
    """Saving each article: opening it, the full-page capture, the record."""

    def file_name(self, number, result):
        name = self.images.sanitize_filename(' - '.join(p for p in (result['source'], result['title']) if p)) or 'article'
        while len(name.encode('utf-8')) > 140:
            name = name[:-1]
        return '%d.%s.png' % (number, name.rstrip('. '))

    # Open an article (or a Google link that redirects to it); returns the final address.
    # A page that keeps loading longer than page_timeout is captured as it is.
    def open_article(self, browser, url, page_timeout=30):
        from selenium.common.exceptions import TimeoutException
        browser.set_page_load_timeout(page_timeout)
        try:
            browser.get(url)
        except TimeoutException:
            browser.execute_script("window.stop();")
        # Google's waiting page redirects with JavaScript, after a delay
        deadline = time.time() + 30
        while self.is_google_link(browser.current_url) and time.time() < deadline:
            time.sleep(0.5)
        time.sleep(2)
        return browser.current_url

    # Save a screenshot of the whole page open in the browser as a PNG
    def capture_page(self, browser, path, max_height=20000):
        from selenium.common.exceptions import WebDriverException
        try:
            page_shots.scroll_for_lazy_images(browser, max_height)
            width, full_height, window_height = page_shots.page_size(browser)
            height = min(full_height, max_height)
            page_shots.save_png(browser, path, {'x': 0, 'y': 0, 'width': width, 'height': height})
            note = ' (cut at %d px)' % max_height if full_height > max_height else ''
            if height <= window_height + 1:
                # a page that cannot scroll is usually covered by a login wall, paywall or cookie banner
                note += (' - only one screen tall: the article may be behind a login wall, paywall or cookie '
                         'banner (try --accept_cookies, or log in once with --show_browser --chrome_profile)')
            return 'success', 'Saved Screenshot ====> %s [%dx%d]%s' % (os.path.basename(path), width, height, note)
        except (WebDriverException, OSError, IOError, KeyError, ValueError) as e:
            return 'fail', 'Could not save the screenshot: ' + str(e).strip().split('\n')[0]

    # Chrome has crashed or its window was closed: the session cannot be used any more
    def browser_is_gone(self, error):
        return bool(re.search(r'invalid session id|session deleted|chrome not reachable|disconnected|'
                              r'no such window|target window already closed|connection refused',
                              str(error), re.I))

    def start_browser(self, arguments):
        browser = self.images.start_browser(arguments['chromedriver'], arguments['show_browser'],
                                            arguments['chrome_profile'], arguments['proxy'],
                                            arguments['language'])
        page_shots.set_screenshot_size(browser, arguments['width'] or 1280)
        return browser

    # Open the article, then capture it. If Chrome crashed, start it again and retry once.
    # Returns (status, message); status is 'saved', 'blocked', 'skipped' or 'failed'.
    def save_article(self, result, path, record, arguments):
        for attempt in (1, 2):
            try:
                result['link'] = self.open_article(self.browser, result['link'], int(arguments['page_timeout'] or 30))
                if result['link'] in record:
                    # only known now: Google gave this article's address after its waiting page
                    return 'skipped', 'Already saved to this folder, skipping.'
                if arguments['accept_cookies']:
                    clicked = cookie_banners.accept_cookie_banner(self.browser)
                    if clicked and not arguments['silent_mode']:
                        print('Accepted the cookie banner (%s)' % clicked)
                reason = blocking.page_blocked_reason(self.browser)
                if reason:
                    return 'blocked', 'Not saved: %s (%s)' % (reason, result['link'])
                status, message = self.capture_page(self.browser, path, int(arguments['max_height'] or 20000))
                return ('saved' if status == 'success' else 'failed'), message
            except Exception as e:
                if attempt == 1 and self.browser_is_gone(e):
                    print("Chrome stopped responding; starting it again...")
                    try:
                        self.browser.quit()
                    except Exception:
                        pass
                    self.browser = self.start_browser(arguments)
                    continue
                return 'failed', 'Could not open ' + result['link'] + ': ' + str(e).strip().split('\n')[0]
        return 'failed', 'Could not open ' + result['link']

    def download(self, arguments):
        for name in cli.args_list:
            arguments.setdefault(name, None)
        if not arguments['keywords']:
            raise ValueError('keywords is a required argument')

        limit = int(arguments['limit'] or (100 if arguments['deep'] else 10))
        main_directory = arguments['output_directory'] or 'downloads'
        keywords = [k.strip() for k in arguments['keywords'].split(',') if k.strip()]

        paths = {}
        total_errors = 0
        self.browser = None
        try:
            for keyword in keywords:
                if self.browser is None:  # one Chrome window for the searches and the articles
                    self.browser = self.start_browser(arguments)
                total_errors += self._search_and_save(keyword, limit, main_directory, arguments, paths)
        finally:
            if self.browser is not None:
                self.browser.quit()
                self.browser = None
        return paths, total_errors

    # Search one keyword and save its articles; returns the number of errors
    def _search_and_save(self, keyword, limit, main_directory, arguments, paths):
        silent = arguments['silent_mode']
        errors = 0
        print("\nSearching Google News for: " + keyword)
        folder = os.path.join(main_directory, self.images.sanitize_filename(keyword))
        record = set()
        if not arguments['links_only'] and not arguments['redownload']:
            record = self._load_record(folder)

        results = self.search(keyword, limit + len(record), arguments, self.browser)
        if record:
            fresh = [r for r in results if r['link'] not in record]
            if len(results) - len(fresh) and not silent:
                print("Skipping %d articles already saved to this folder "
                      "(use --redownload to save them again)." % (len(results) - len(fresh)))
            results = fresh
        results = results[:limit]
        if not results:
            print("No new articles found.")
            paths[keyword] = []
            return errors
        if len(results) < limit and not silent:
            print("Only %d articles were found for this search." % len(results))
        if not os.path.isdir(folder):
            os.makedirs(folder)

        number = self.images.next_free_number(folder)
        saved = []
        for result in results:
            if not silent:
                link = result['link'] if not self.is_google_link(result['link']) else '(address via Google; see news.json)'
                print("%s | %s | %s\n    %s" % (result['source'] or '?', result['age'] or '?', result['title'], link))
            if arguments['links_only']:
                continue
            path = os.path.join(folder, self.file_name(number, result))
            status, message = self.save_article(result, path, record, arguments)
            if status != 'skipped' or not silent:
                print(message)
            result['status'] = status
            result['resolved'] = not self.is_google_link(result['link'])
            if status == 'saved':
                result['file'] = os.path.abspath(path)
                saved.append(result['file'])
                self._append_record(folder, result['link'])
                number += 1
            elif status in ('blocked', 'failed'):
                errors += 1
            if arguments['delay']:
                time.sleep(float(arguments['delay']))

        # the list of articles (title, source, age, snippet, link, file) is saved next to the screenshots
        self._update_index(folder, [r for r in results if r.get('status') != 'skipped'])
        if arguments['links_only']:
            print("Links saved to " + os.path.join(folder, 'news.json'))
        paths[keyword] = saved
        return errors

    def _load_record(self, folder):
        return self.images.load_download_record(folder, client.SAVED_RECORD_FILE)

    def _append_record(self, folder, url):
        self.images.append_download_record(folder, url, client.SAVED_RECORD_FILE)

    # news.json keeps every article listed so far for this keyword, newest run last
    def _update_index(self, folder, results):
        index_path = os.path.join(folder, 'news.json')
        entries = []
        try:
            with open(index_path) as f:
                entries = json.load(f)
        except (IOError, OSError, ValueError):
            pass
        position = dict((e.get('link'), i) for i, e in enumerate(entries))
        for result in results:
            if result['link'] in position:
                entries[position[result['link']]].update(result)
            else:
                position[result['link']] = len(entries)
                entries.append(result)
        with open(index_path, 'w') as f:
            json.dump(entries, f, indent=4, ensure_ascii=False)
