"""GoogleBrowser (macOS): one real Google Chrome for the computer, started in the
background, hidden by its pid, with its own profile; sessions attach to it over its debugging port.
A hidden app draws nothing, so it is for Google pages, never screenshots. It keeps one tab: new tabs
and chromedriver's tab switching would bring it to the front."""

import os
import re
import subprocess
import sys
import threading
import time
from urllib.parse import urljoin

from cuttings.browser import google_keeper, google_lane, mac_chrome, shared_files
from cuttings.search import google_links


# ------------------------------------------------------------------ the Google browser
# the folder holding the cuttings package: the keeper's cwd, so a source checkout imports it
PACKAGE_PARENT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


class GoogleBrowser(object):

    def __init__(self, lane, home=google_lane.HOME, seed_profile=None, accept_language=None, language=None, upstream=None,
                 allow_private=False, idle=google_lane.IDLE):
        self.lane, self.home = lane, home
        self.profile = os.path.join(home, 'profile')
        self.seed_profile, self.accept_language, self.language = seed_profile, accept_language, language
        self.upstream, self.allow_private, self.idle = upstream, allow_private, idle
        self.state_path = os.path.join(home, 'browser.json')
        self.guard_path = os.path.join(home, 'guard.json')
        self.host_lock = os.path.join(home, 'browser.lock')
        self.driver, self.port = None, None
        self.thread_lock = threading.RLock()

    def state(self):
        return shared_files.read_json(self.state_path)

    def running(self):
        state = self.state()
        return state if state.get('pid') and shared_files.pid_alive(state['pid']) and state.get('port') else None

    def ensure(self):
        """The debugging port of the Google browser, started when no session has it running."""
        with shared_files.FileLock(self.host_lock, 60):
            state = self.state()
            if state.get('pid') and shared_files.pid_alive(state['pid']) and shared_files.pid_alive(state.get('keeper')) \
                    and mac_chrome.port_answers(state.get('port')):
                return state['port']
            self._stop(state)
            return self._start()

    def _stop(self, state):
        for key in ('pid', 'keeper'):
            if state.get(key) and shared_files.pid_alive(state[key]):
                mac_chrome.terminate(state[key], 5)
        leftover = mac_chrome.profile_pid(self.profile)
        if leftover:
            mac_chrome.terminate(leftover, 5)
        for path in (self.state_path, self.guard_path):
            google_keeper.remove(path)

    def _start(self):
        if not os.path.isdir(self.profile):
            if self.seed_profile and os.path.isdir(self.seed_profile):
                from cuttings.browser import chrome_profile  # carries the tool's Google cookies over
                chrome_profile.copy_profile(self.seed_profile, self.profile)
            else:
                os.makedirs(self.profile, mode=0o700)
        mac_chrome.write_prefs(self.profile, self.accept_language)
        port_file = os.path.join(self.profile, 'DevToolsActivePort')
        try:
            os.remove(port_file)
        except OSError:
            pass
        keeper_log = open(os.path.join(self.home, 'keeper.log'), 'a')
        command = google_keeper.keeper_command(sys.executable, ['keep', '--home', self.home,
                                                                '--idle', str(int(self.idle))])
        if self.upstream:
            command += ['--upstream', self.upstream]
        if self.allow_private:
            command += ['--allow-private']
        keeper = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=keeper_log,
                                  start_new_session=True, cwd=PACKAGE_PARENT)
        keeper_log.close()
        deadline = time.time() + 15
        guard = None
        while time.time() < deadline:
            guard = shared_files.read_json(self.guard_path).get('address') if shared_files.read_json(self.guard_path).get('keeper') == keeper.pid else None
            if guard or keeper.poll() is not None:
                break
            time.sleep(0.05)
        if not guard:
            raise RuntimeError('the Google browser\'s guard did not start: %s (%s)' % (
                google_keeper.last_said(self.home) or 'it said nothing', os.path.join(self.home, 'keeper.log')))
        arguments = ['--user-data-dir=' + self.profile, '--remote-debugging-port=0', '--no-first-run',
                     '--no-default-browser-check', '--disable-blink-features=AutomationControlled',
                     '--proxy-server=' + guard, '--proxy-bypass-list=<-loopback>'] + google_lane.NO_THROTTLE
        if self.language:
            arguments.append('--lang=' + self.language)
        subprocess.run(['open', '-n', '-g', '-j', '-a', mac_chrome.chrome_app(), '--args'] + arguments, check=True, timeout=30,
                       capture_output=True)
        deadline = time.time() + 30
        port = None
        while time.time() < deadline and port is None:
            try:
                with open(port_file) as f:
                    port = int(f.read().split()[0])
            except (IOError, OSError, ValueError, IndexError):
                time.sleep(0.05)
        pid = mac_chrome.profile_pid(self.profile)
        if port is None or pid is None:
            mac_chrome.terminate(keeper.pid, 2)
            raise RuntimeError('Google Chrome did not start in the background')
        self._window(pid, 'hide')
        now = time.time()
        shared_files.write_json(self.state_path, {'pid': pid, 'port': port, 'keeper': keeper.pid, 'guard': guard,
                                     'profile': self.profile, 'started': now, 'last_used': now})
        return port

    def attach(self, one_tab=True):
        """This session's chromedriver on the Google browser (attached once, again after a restart).
        one_tab=False leaves other tabs alone: a sign-in in progress may have opened a popup (Google or
        Apple sign-in, a code check) that closing would break."""
        with self.thread_lock:
            port = self.ensure()
            if self.driver is not None and self.port == port:
                try:
                    self.driver.current_url
                    return self.driver
                except Exception:
                    pass
            self.detach()
            from selenium import webdriver
            options = webdriver.ChromeOptions()
            options.debugger_address = '127.0.0.1:%d' % port
            options.page_load_strategy = 'eager'   # Google's results are in the page once it is parsed
            options.set_capability('unhandledPromptBehavior', 'dismiss')
            self.driver, self.port = webdriver.Chrome(options=options), port
            self.driver.set_page_load_timeout(45)
            if one_tab:
                self._one_tab()
            return self.driver

    def _one_tab(self):
        """Keep exactly one tab (new tabs unhide the app; switching between them activates it)."""
        try:
            current = self.driver.current_window_handle
        except Exception:   # the user closed the window: Chrome runs on without one
            target = self.driver.execute_cdp_cmd('Target.createTarget', {'url': 'about:blank'})
            self.driver.switch_to.window(target['targetId'])
            self.hide()
            current = target['targetId']
        for extra in self.driver.window_handles:
            if extra != current:
                try:   # chromedriver's window handles are the tabs' target ids
                    self.driver.execute_cdp_cmd('Target.closeTarget', {'targetId': extra})
                except Exception:
                    pass

    def detach(self):
        """Let go of the Google browser; it keeps running for the other sessions."""
        driver, self.driver = self.driver, None
        if driver is not None:
            try:
                driver.quit()   # an attached chromedriver leaves Chrome running (measured)
            except Exception:
                pass

    def touch(self):
        def update():
            state = self.state()
            if state.get('pid'):
                state['last_used'] = time.time()
                shared_files.write_json(self.state_path, state)
        try:
            with shared_files.FileLock(self.host_lock, 10):
                update()
        except TimeoutError:
            pass

    def pinned(self):
        return bool(self.state().get('pinned'))

    def set_pinned(self, value):
        with shared_files.FileLock(self.host_lock, 10):
            state = self.state()
            if state.get('pid'):
                state['pinned'] = bool(value)
                shared_files.write_json(self.state_path, state)

    def _window(self, pid, action):
        helper = mac_chrome.window_helper()
        if not helper or not pid:
            return ''
        try:
            return subprocess.run([helper, str(pid), action], capture_output=True, text=True, timeout=10).stdout.strip()
        except (OSError, subprocess.SubprocessError):
            return ''

    def hide(self):
        state = self.running()
        return self._window(state['pid'], 'hide') if state else ''

    def show(self):
        """Unhide and bring the Google browser to the front, on the page it shows (a CAPTCHA)."""
        state = self.running()
        if not state:
            return False
        result = self._window(state['pid'], 'activate')
        if 'active=true' not in result and sys.platform == 'darwin':
            try:  # macOS may not let a background process activate another app: ask System Events
                subprocess.run(['osascript', '-e', 'tell application "System Events" to set frontmost of (first '
                                'process whose unix id is %d) to true' % int(state['pid'])], capture_output=True,
                               timeout=5)
            except (OSError, subprocess.SubprocessError):
                pass
        return True

    def blocked(self, driver):
        """True when the tab shows Google's CAPTCHA (no request: it reads the open page)."""
        try:
            url, source = driver.current_url, driver.page_source
        except Exception:
            return False
        return '/sorry/' in url or 'id="captcha-form"' in source or bool(google_lane.UNUSUAL.search(source))

    def captcha_solved(self):
        """For the lane: True when the tab left the CAPTCHA (the user solved it), False when it is still
        there, None when the Google browser is not running."""
        if not self.running():
            return None
        try:
            return not self.blocked(self.attach())
        except Exception:
            return None

    def resolve(self, driver, link, max_wait=60, cancel=None, turn=None):
        """(address, outcome) of a Google redirect link, followed inside the Google browser as a click would
        be - with its cookies - and stopped as soon as the destination answers (its page is not loaded).
        Google's waiting page ("<meta refresh> N s") is waited out up to LOOKUP_MAX_DELAY; beyond that the
        outcome is 'slowed' (Google's sign that lookups go too fast). outcome: ok | slowed | failed."""
        def where():
            history = driver.execute_cdp_cmd('Page.getNavigationHistory', {})
            return history['entries'][history['currentIndex']]['url']

        def done(url, outcome):
            try:
                driver.execute_cdp_cmd('Page.stopLoading', {})
                driver.execute_cdp_cmd('Page.navigate', {'url': 'about:blank'})
            except Exception:
                pass
            return url, outcome

        current = link
        for hop in range(4):
            if hop and turn is not None:
                turn.next_page()
            navigation = driver.execute_cdp_cmd('Page.navigate', {'url': current})
            if navigation.get('errorText'):
                return done(link, 'failed')
            landed = where()
            if not google_lane.is_google(landed):
                return done(landed, 'ok')
            if '/sorry/' in landed:
                return link, 'captcha'   # left on the page, for the user
            meta = driver.execute_cdp_cmd('Runtime.evaluate', {
                'expression': "(document.querySelector('meta[http-equiv=refresh i]') || {}).content || ''",
                'returnByValue': True}).get('result', {}).get('value') or ''
            found = re.match(r'\s*(\d+)\s*;\s*url\s*=\s*(.+)', meta, re.I)
            delay = int(found.group(1)) if found else 5   # no meta refresh: a script may move it on
            if delay > min(max_wait, google_lane.LOOKUP_MAX_DELAY):
                return done(link, 'slowed')
            deadline = time.time() + delay + 8
            while time.time() < deadline:   # Chrome follows the waiting page itself
                if cancel is not None and cancel.is_set():
                    return done(link, 'failed')
                time.sleep(0.25)
                landed = where()
                if not google_lane.is_google(landed):
                    return done(landed, 'ok')
            if not found:
                # no timed redirect and nothing moved: Google's "Redirect Notice" names the address for a person to
                # click (taken, as that click); any other page is said in the lane's log, to be understood later
                shown = driver.execute_cdp_cmd('Runtime.evaluate', {'expression': google_links.NOTICE_JS, 'returnByValue': True})
                shown = shown.get('result', {}).get('value') or {}
                if shown.get('notice') and shown.get('address') and not google_lane.is_google(shown['address']):
                    return done(shown['address'], 'ok')
                if turn is not None:
                    turn.detail = 'stayed on %s' % (shown.get('said') or 'a page with no redirect')[:160]
                return done(link, 'failed')
            current = urljoin(landed, found.group(2).strip('\'" '))
        return done(link, 'failed')

    def close(self):
        """Close the Google browser for every session (browser(action="close", google=True))."""
        self.detach()
        with shared_files.FileLock(self.host_lock, 30):
            self._stop(self.state())
