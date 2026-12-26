"""The session: one browser, one project, the manifest. Split into mixins by concern."""

import os
import random
import re
import string
import threading
import time as _time

from cuttings.browser import google_chrome, google_lane, mac_chrome
from cuttings.browser.egress_guard import EgressGuard
from cuttings.mcp_server import config, session_checks, session_chrome, session_google, session_project, state
from cuttings.search import google_params
from cuttings.search.images.client import ImageSearch


class Session(session_project.ProjectMixin, session_chrome.ChromeMixin, session_checks.CheckMixin,
              session_google.GoogleMixin):
    """One Chrome window and one project for the whole Claude session. Selenium is not
    thread-safe and tools run in worker threads, so every browser use holds the lock."""

    def __init__(self):
        self.lock = threading.RLock()
        self.images = ImageSearch()
        self.browser = None
        mode = os.environ.get('CUTTINGS_BROWSER', '').strip().lower()
        if mode not in ('auto', 'visible', 'hidden'):
            legacy = os.environ.get('CUTTINGS_SHOW_BROWSER')
            mode = {'1': 'visible', '0': 'hidden'}.get(legacy, 'auto')
        self.mode = mode
        self.browser_visible = False   # whether the running Chrome has a window
        self.visible_sites = set()     # auto mode: sites that needed the window this session
        self.pinned_visible = False    # browser(action="show"): the window stays until "hide"
        self.parked = None             # a window kept for the user to solve a check (session_checks)
        self.images.on_captcha = self.present  # Google's CAPTCHA wait: show the window first
        self.chrome_profile = os.path.abspath(os.path.expanduser(
            os.environ.get('CUTTINGS_CHROME_PROFILE', '~/.cuttings/chrome-profile')))
        self.profile_copy = None   # this session's copy, when another session uses the shared profile
        self.profile_note = ''
        try:
            minutes = float(os.environ.get('CUTTINGS_BROWSER_IDLE', '10'))
        except ValueError:
            minutes = 10
        self.idle_close = max(0, minutes) * 60
        self.last_used = _time.time()
        self.idle_closed = 0       # how many times an idle Chrome was closed
        self.health = None         # (time, results, deep) of the last health check
        self.orphans_closed = []   # Chromes of earlier servers closed at start
        self.language = os.environ.get('CUTTINGS_LANGUAGE') or None
        self.proxy = os.environ.get('CUTTINGS_PROXY') or None
        self.images.proxy = self.proxy
        self.projects = os.path.expanduser(os.environ.get('CUTTINGS_PROJECTS', '~/video-assets'))
        # every Google request of every session on this computer goes through one lane; on macOS through
        # one real, hidden Chrome (google_browser.py)
        self.lane = google_lane.GoogleLane()
        self.google_note = mac_chrome.available()
        accept = google_params.accept_language(self.language)
        upstream = self.proxy if self.proxy and re.match(r'^(https?://)?[^/]+$', self.proxy) else None
        self.google = None if self.google_note else google_chrome.GoogleBrowser(
            self.lane, seed_profile=self.chrome_profile, accept_language=accept,
            language=accept.split(',')[0] if accept else None, upstream=upstream,
            allow_private=os.environ.get('CUTTINGS_ALLOW_PRIVATE') == '1')
        self.project, self.project_source = self.starting_project()
        self.remembered = self.project if self.project_source == 'the project used last' else None
        # ids carry a tag for this server run (img-kq3), so an id left over from before a restart
        # is refused instead of silently meaning a different result
        self.tag = ''.join(random.choice(string.ascii_lowercase) for _ in range(2))
        self.ids_lock = threading.Lock()    # ids (tools can run in parallel)
        self.files_lock = threading.RLock()  # file numbers, manifest, project
        self.reserved = {}        # folder -> highest file number handed out
        self.results = {}         # id -> result record
        self.counters = {}
        self.jobs = {}            # job id -> Job
        self.guard = None         # EgressGuard: all traffic of the session goes through it
        self.guard_address = None
        self.guard_note = ''
        self.last_google = 0.0
        # as many workers as jobs may run: a job never waits unseen behind others (each takes its own locks)
        self.job_pool = state.ProjectPool(max_workers=config.MAX_ACTIVE_JOBS, thread_name_prefix='cuttings-job')
        self.whisper_holder = None            # what is being transcribed now (shown to the ones waiting)
        self.resolve_lock = threading.Lock()  # one link lookup job at a time: Google paces them
        self.whisper_lock = threading.Lock()  # one transcription at a time: it uses every CPU core
        self.transcribing = {}                # video path -> job id
        self.cache = {}           # cache key -> file (screenshots, fetched images)
        self.articles = {}        # url -> (header, text)

    # ---- traffic guard ----
    def start_guard(self):
        """Send Chrome, image downloads and yt-dlp through the egress guard, which only connects to
        public addresses. A user's HTTP proxy (CUTTINGS_PROXY) becomes the guard's upstream; a SOCKS proxy
        cannot be chained, so then only the checks before opening an address apply."""
        if self.guard is not None:
            return
        allow_private = os.environ.get('CUTTINGS_ALLOW_PRIVATE') == '1'
        if self.proxy and not re.match(r'^(https?://)?[^/]+$', self.proxy):
            self.guard_note = ('CUTTINGS_PROXY %s is not an HTTP proxy: traffic is not checked when connecting, '
                               'only before opening an address.' % self.proxy)
            return
        self.guard = EgressGuard(allow_private=allow_private, upstream=self.proxy)
        self.guard_address = self.guard.start()
        self.images.proxy = self.guard_address

    def browser_proxy(self):
        return self.guard_address or self.proxy

    def download_proxy(self):
        return ('http://' + self.guard_address) if self.guard_address else self.proxy

    # ---- project and manifest ----
    LAST_PROJECT = '.last_project'
