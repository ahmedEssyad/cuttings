"""Chrome for the image search: starting it, the results page, CAPTCHAs, tabs."""

import os
import re
import sys
import time

from cuttings.search import google_params
from cuttings.search.images import settings


class BrowserMixin:
    """Chrome for the image search: starting it, the results page, CAPTCHAs, tabs."""

    # Start Chrome through Selenium (Google needs JavaScript). Exits with a message if Chrome
    # or chromedriver cannot be started.
    # language: sites that offer several languages serve this one (Accept-Language)
    # extra_arguments / extra_prefs: more Chrome switches and preferences (used by the MCP server)
    # fake_headless_user_agent: in headless mode, report a regular Chrome instead of HeadlessChrome
    # (behaviour of the original project; False keeps Chrome's own user agent)
    def start_browser(self,chromedriver,show_browser=False,chrome_profile=None,proxy=None,language=None,
                      extra_arguments=None,extra_prefs=None,fake_headless_user_agent=True,
                      exit_on_error=True):
        from selenium import webdriver
        from selenium.webdriver.chrome.service import Service
        from selenium.webdriver.chrome.options import Options

        options = Options()
        options.add_argument('--no-sandbox')
        options.add_argument('--disable-dev-shm-usage')
        options.add_argument('--disable-blink-features=AutomationControlled')
        options.add_experimental_option('excludeSwitches', ['enable-automation'])
        options.add_experimental_option('useAutomationExtension', False)
        # pages that open alert()/confirm() pop-ups: dismiss them instead of failing the next command
        try:
            options.unhandled_prompt_behavior = 'dismiss'
        except AttributeError:
            options.set_capability('unhandledPromptBehavior', 'dismiss')
        prefs = dict(extra_prefs or {})
        accept_language = google_params.accept_language(language)
        if accept_language:
            options.add_argument('--lang=' + accept_language.split(',')[0])
            prefs['intl.accept_languages'] = accept_language
        if prefs:
            options.add_experimental_option('prefs', prefs)
        for argument in extra_arguments or []:
            options.add_argument(argument)
        if not show_browser:
            options.add_argument('--headless=new')
            options.add_argument('--window-size=%d,%d' % google_params.HEADLESS_WINDOW)
            user_agent = google_params.chrome_user_agent() if fake_headless_user_agent else None
            if user_agent:  # the installed Chrome's own, without "Headless" (google_params)
                options.add_argument('--user-agent=' + user_agent)
        # A persistent profile keeps Google's cookies between runs, so a CAPTCHA solved
        # once (and the cookie consent screen) is remembered instead of shown every run.
        if chrome_profile:
            options.add_argument('--user-data-dir=' + os.path.abspath(os.path.expanduser(chrome_profile)))
        # Chrome does not read the http_proxy environment variables, so the search
        # itself would bypass --proxy without this
        if proxy:
            options.add_argument('--proxy-server=' + proxy)

        try:
            if chromedriver:
                service = Service(chromedriver)
                browser = webdriver.Chrome(service=service, options=options)
            else:
                # Try to use webdriver-manager if no chromedriver specified
                try:
                    from webdriver_manager.chrome import ChromeDriverManager
                    service = Service(ChromeDriverManager().install())
                    browser = webdriver.Chrome(service=service, options=options)
                except:
                    # Fallback to default
                    browser = webdriver.Chrome(options=options)
        except Exception as e:
            if not exit_on_error:  # the MCP server explains the failure itself
                raise
            print("Looks like we cannot locate the path the 'chromedriver' (use the '--chromedriver' "
                  "argument to specify the path to the executable.) or google chrome browser is not "
                  "installed on your machine (exception: %s)" % e)
            sys.exit(1)

        # navigator.webdriver is false through --disable-blink-features=AutomationControlled, as in a
        # normal Chrome (the old script that made it undefined was itself a sign: measured)
        if show_browser:
            browser.set_window_size(1024, 768)
        else:  # a screen at least as large as the window
            try:
                browser.execute_cdp_cmd('Emulation.setDeviceMetricsOverride', {
                    'width': 0, 'height': 0, 'deviceScaleFactor': 0, 'mobile': False,
                    'screenWidth': google_params.HEADLESS_SCREEN[0], 'screenHeight': google_params.HEADLESS_SCREEN[1]})
            except Exception:
                pass
        return browser

    def settle(self, browser):
        ready = self.results_ready
        if ready is None:
            time.sleep(self.SEARCH_SETTLE)
            return
        deadline = time.time() + self.SEARCH_SETTLE
        while True:
            try:
                if ready(browser):
                    return
            except Exception:
                pass
            if time.time() >= deadline:
                return
            time.sleep(0.2)

    def open_search_page(self,browser,url,show_browser=False,captcha_timeout=300):
        browser.get(url)
        self.settle(browser)

        if self.is_blocked_page(browser.page_source, browser.current_url):
            if not show_browser:
                print("\nGoogle blocked this request with a CAPTCHA ('unusual traffic from your computer network').\n"
                      "Run again with '--show_browser' (and '--chrome_profile') to solve it yourself in a Chrome window,\n"
                      "or wait for the block to expire and use '--delay' to slow down.")
                return False
            if not self.wait_for_captcha(browser, captcha_timeout):
                print("\nThe CAPTCHA was not solved within %d seconds. Skipping this search." % captcha_timeout)
                return False
            time.sleep(2)
        return True

    # Scroll down the results page so more results are loaded. Stops early once
    # have_enough(browser) is True, or when the end of the results is reached.
    def scroll_results(self,browser,have_enough=None,max_steps=80):
        from selenium.webdriver.common.keys import Keys
        from selenium.webdriver.common.by import By

        element = browser.find_element(By.TAG_NAME, "body")
        last_height, last_y, stalled = -1, -1, 0
        for step in range(1, max_steps + 1):
            element.send_keys(Keys.PAGE_DOWN)
            time.sleep(0.3)  # bot id protection
            if step % 5:
                continue
            try:
                if have_enough is not None and have_enough(browser):
                    return
                values = browser.execute_script(
                    "return [document.body.scrollHeight, window.innerHeight + window.scrollY >= document.body.scrollHeight - 2,"
                    " window.scrollY];")
                height, at_bottom = values[0], values[1]
                y = values[2] if len(values) > 2 else None   # None: not known, counts as moving
            except Exception:
                return
            # a page that no longer moves is at its end too (a hidden window may never report the bottom:
            # every video search scrolled 80 steps, 25 s, for nothing)
            moved = y is None or y != last_y
            if height != last_height or (not at_bottom and moved):
                last_height, last_y, stalled = height, y, 0
                continue
            last_y = y
            # at the bottom and nothing new loaded: try the "More results" button, else stop
            if self.click_more_results(browser):
                stalled = 0
                time.sleep(2)
                continue
            stalled += 1
            if stalled >= 2:
                return

    # Click Google's "More results" / "Show more results" button if it is shown
    def click_more_results(self,browser):
        from selenium.webdriver.common.by import By
        xpath = ("//input[@value='Show more results'] | "
                 "//*[self::span or self::div or self::a][normalize-space(text())='More results' "
                 "or normalize-space(text())='Show more results']")
        for element in browser.find_elements(By.XPATH, xpath):
            try:
                if element.is_displayed():
                    element.click()
                    return True
            except Exception:
                pass
        return False

    # Download Page using Selenium (required for modern Google Images).
    # wanted: stop scrolling once this many image links are on the page.
    # browser: an already open browser to reuse (it is then not closed here).
    def download_extended_page(self,url,chromedriver,show_browser=False,chrome_profile=None,captcha_timeout=300,proxy=None,wanted=None,browser=None):
        own_browser = browser is None
        if own_browser:
            browser = self.start_browser(chromedriver, show_browser, chrome_profile, proxy)
        try:
            if not self.open_search_page(browser, url, show_browser, captcha_timeout):
                return browser.page_source

            print("Getting you a lot of images. This may take a few moments...")
            have_enough = None
            if wanted:
                pattern = re.compile(settings.IMAGE_URL_PATTERN, re.IGNORECASE)
                have_enough = lambda b: len(set(pattern.findall(b.page_source))) >= wanted
            self.scroll_results(browser, have_enough)
            print("Reached end of Page.")
            time.sleep(0.5)

            return browser.page_source #page source
        finally:
            if own_browser:
                browser.quit()

    # Wait for the user to solve Google's CAPTCHA in the visible Chrome window
    def wait_for_captcha(self, browser, timeout):
        # on_captcha: optional function called before waiting (the MCP server brings its window to the front)
        on_captcha = getattr(self, 'on_captcha', None)
        if on_captcha is not None:
            try:
                on_captcha()
            except Exception:
                pass
        print("\nGoogle is asking for a CAPTCHA. Please solve it in the Chrome window.\n"
              "Downloading will continue automatically once it is solved (waiting up to %d seconds)..." % timeout)
        deadline = time.time() + timeout
        while time.time() < deadline:
            time.sleep(2)
            try:
                if not self.is_blocked_page(browser.page_source, browser.current_url):
                    print("CAPTCHA solved, continuing.")
                    return True
            except Exception:
                return False  # the window was closed
        return False

    # Detect Google's "unusual traffic" / CAPTCHA interstitial page
    # (Normal results pages mention '/sorry/index' in their JavaScript, so the page
    # source is not checked for it; the CAPTCHA page itself is served from google.com/sorry/)
    def is_blocked_page(self, source, url=''):
        return ('id="captcha-form"' in source or
                'Our systems have detected unusual traffic' in source or
                '/sorry/' in url)

    # Finding 'Next Image' from the given raw page
    def get_next_tab(self,s):
        start_line = s.find('class="dtviD"')
        if start_line == -1:  # If no links are found then give an error!
            end_quote = 0
            link = "no_tabs"
            return link,'',end_quote
        else:
            start_line = s.find('class="dtviD"')
            start_content = s.find('href="', start_line + 1)
            end_content = s.find('">', start_content + 1)
            url_item = "https://www.google.com" + str(s[start_content + 6:end_content])
            url_item = url_item.replace('&amp;', '&')

            start_line_2 = s.find('class="dtviD"')
            s = s.replace('&amp;', '&')
            start_content_2 = s.find(':', start_line_2 + 1)
            end_content_2 = s.find('&usg=', start_content_2 + 1)
            url_item_name = str(s[start_content_2 + 1:end_content_2])

            chars = url_item_name.find(',g_1:')
            chars_end = url_item_name.find(":", chars + 6)
            if chars_end == -1:
                updated_item_name = (url_item_name[chars + 5:]).replace("+", " ")
            else:
                updated_item_name = (url_item_name[chars+5:chars_end]).replace("+", " ")

            return url_item, updated_item_name, end_content

    # Getting all links with the help of '_images_get_next_image'
    def get_all_tabs(self,page):
        tabs = {}
        while True:
            item,item_name,end_content = self.get_next_tab(page)
            if item == "no_tabs":
                break
            else:
                if len(item_name) > 100 or item_name == "background-color":
                    break
                else:
                    tabs[item_name] = item  # Append all the links in the list named 'Links'
                    time.sleep(0.1)  # Timer could be used to slow down the request for image downloads
                    page = page[end_content:]
        return tabs
