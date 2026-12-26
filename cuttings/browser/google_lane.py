"""Every Google request made on this computer, by any session, goes through one lane.

Why (measured 26 Nov 2026 on macOS): a headless Chrome whose user agent contradicted its client hints
went straight to Google's CAPTCHA, sessions paced themselves separately on one IP address, and link
lookups came from a bare client. GoogleLane is a lock for the whole computer (fcntl), a pace between
requests, an hourly cap, cool-downs on Google's warning signs, no request while a CAPTCHA waits for the
user, and a log of every request (log.jsonl)."""

import contextlib
import datetime
import json
import os
import re
import time
from urllib.parse import urlparse

from cuttings.browser import shared_files


HOME = os.path.expanduser(os.environ.get('CUTTINGS_GOOGLE_HOME', '~/.cuttings/google'))


def _number(name, default):
    try:
        return float(os.environ.get(name, default))
    except ValueError:
        return default


SPACING = _number('CUTTINGS_GOOGLE_SPACING', 5)          # seconds between two Google requests, machine-wide
PER_HOUR = int(_number('CUTTINGS_GOOGLE_PER_HOUR', 200))   # Google requests per hour, machine-wide
IDLE = _number('CUTTINGS_GOOGLE_IDLE', 15) * 60           # the Google browser closes after this long unused
LANE_WAIT = 180                 # longest wait for another session's Google request to finish
LOOKUP_MAX_DELAY = 10           # Google's waiting page asks more: lookups stop for a while
SLOW_SECONDS = 15 * 60          # after "slowed": lookups paused, searches 3x further apart
REFUSED_SECONDS = 15 * 60       # after "unusual traffic" without a CAPTCHA (doubles, at most 4 h)
CAPTCHA_SECONDS = 60 * 60       # a CAPTCHA whose page is gone unsolved: no request for this long (doubles, max 4 h)
LONGEST_PAUSE = 4 * 3600
KEEP_CHECK = 5
NO_THROTTLE = ['--disable-backgrounding-occluded-windows', '--disable-renderer-backgrounding',
               '--disable-background-timer-throttling']
GOOGLE_HOST = re.compile(r'(^|\.)google\.[a-z.]+$')
UNUSUAL = re.compile(r'Our systems have detected unusual traffic|unusual traffic from your computer', re.I)


class GooglePaused(Exception):
    """The site is not asked now: until (a time), reason (text). name: whose lane (Google, X, ...)."""

    def __init__(self, until, reason, name='Google'):
        Exception.__init__(self, reason)
        self.until, self.reason, self.name = until, reason, name

    def message(self):
        minutes = max(1, int((self.until - time.time() + 59) // 60))
        return ('No %s request now: %s. Next one possible at %s (in %d min). Nothing was sent, so this cannot make '
                'it worse; saved results and other tools still work.' % (
                    self.name, self.reason, time.strftime('%H:%M', time.localtime(self.until)), minutes))


class GoogleCaptcha(Exception):
    """A CAPTCHA is waiting for the user (no request is made until it is solved)."""


def is_google(url):
    return bool(GOOGLE_HOST.search((urlparse(url or '').hostname or '').lower()))


# ------------------------------------------------------------------ the lane
class Turn(object):
    """One use of the lane; the caller sets outcome: ok | captcha | slowed | refused | failed. A tool that
    loads several Google pages in one turn (paging, several searches) calls next_page() before each further
    one: it is paced and counted like a request of its own."""

    def __init__(self, kind, what, tool, lane=None, spacing=0, used=0, steps_used=0):
        self.kind, self.what, self.tool = kind, what, tool
        self.outcome, self.via, self.detail = 'ok', '', ''
        self.pages, self._lane, self._spacing, self._used = 1, lane, spacing, used
        self.steps, self._steps_used = 0, steps_used
        self._last = lane.clock() if lane else time.time()

    def next_page(self, gap=None):
        """gap: seconds since the last request of this turn, instead of the lane's spacing (a timeline loading
        its next posts as it is scrolled: a person scrolls faster than they open pages)."""
        lane = self._lane
        if lane is None:
            return
        if self._used + self.pages >= lane.per_hour:
            raise GooglePaused(lane.clock() + 600, lane.cap_reason(), lane.name)
        wait = self._last + (self._spacing if gap is None else gap) - lane.clock()
        if wait > 0:
            lane.sleep(wait)
        self.pages += 1
        self._last = lane.clock()

    def next_step(self, gap):
        """A step inside an open page (a photo viewer's "next"): paced at gap and counted against the lane's own
        steps budget when it has one (steps_per_hour), else as a page."""
        lane = self._lane
        if lane is None:
            return
        if not lane.steps_per_hour:
            return self.next_page(gap)
        if self._steps_used + self.steps >= lane.steps_per_hour:
            raise GooglePaused(lane.clock() + 600, lane.steps_reason(), lane.name)
        wait = self._last + gap - lane.clock()
        if wait > 0:
            lane.sleep(wait)
        self.steps += 1
        self._last = lane.clock()


class GoogleLane(object):

    def __init__(self, home=HOME, spacing=SPACING, per_hour=PER_HOUR, clock=time.time, sleep=time.sleep,
                 name='Google', cap_setting='CUTTINGS_GOOGLE_PER_HOUR', steps_per_hour=None, steps_setting=''):
        self.home, self.spacing, self.per_hour, self.clock, self.sleep = home, spacing, per_hour, clock, sleep
        self.steps_per_hour, self.steps_setting = steps_per_hour, steps_setting   # see Turn.next_step
        self.name, self.cap_setting = name, cap_setting      # the same lane serves signed-in sites (accounts.py)
        self.state_path = os.path.join(home, 'lane.json')
        self.log_path = os.path.join(home, 'log.jsonl')
        self.lock_path = os.path.join(home, 'lane.lock')
        self.state_lock_path = os.path.join(home, 'lane-state.lock')

    def state(self):
        return shared_files.read_json(self.state_path)

    def cap_reason(self):
        return 'the limit of %d %s requests an hour on this computer (%s)%s' % (
            self.per_hour, self.name, self.cap_setting, self.used_by())

    def used_by(self):
        """', shared by 3 sessions: 120 search_news, 50 timeline, ...' - who used the last hour's requests."""
        since = (datetime.datetime.now() - datetime.timedelta(hours=1)).isoformat(timespec='seconds')
        tools, servers = {}, set()
        try:
            with open(self.log_path, encoding='utf-8') as f:
                lines = f.readlines()[-3000:]
        except (IOError, OSError):
            return ''
        for line in lines:
            try:
                entry = json.loads(line)
            except ValueError:
                continue
            if entry.get('time', '') >= since and entry.get('kind') in ('search', 'lookup', 'page'):
                tools[entry.get('tool') or '?'] = tools.get(entry.get('tool') or '?', 0) + (entry.get('pages') or 1)
                servers.add(entry.get('server'))
        if not tools:
            return ''
        used = ', '.join('%d %s' % (n, tool) for tool, n in sorted(tools.items(), key=lambda t: -t[1])[:5])
        return ', shared by %d session%s: %s' % (len(servers), '' if len(servers) == 1 else 's', used)

    def steps_reason(self):
        return 'the limit of %d %s steps inside pages an hour on this computer (%s)' % (
            self.steps_per_hour, self.name, self.steps_setting)

    def change(self, update):
        with shared_files.FileLock(self.state_lock_path, 30):
            current = self.state()
            update(current)
            shared_files.write_json(self.state_path, current)
            return current

    def log(self, entry):
        entry = dict({'time': datetime.datetime.now().isoformat(timespec='seconds'), 'server': os.getpid()}, **entry)
        try:
            os.makedirs(self.home, exist_ok=True)
            with open(self.log_path, 'a', encoding='utf-8') as f:
                f.write(json.dumps(entry, ensure_ascii=False) + '\n')
        except (IOError, OSError):
            pass

    def captcha_waiting(self):
        return bool(self.state().get('captcha_since'))

    @contextlib.contextmanager
    def turn(self, kind, what='', tool=None, captcha_solved=None):
        """Hold the lane for one Google request (kind: search | lookup | open | check). Raises GooglePaused
        (nothing is sent) during a cool-down, at the hourly cap or when another session holds the lane too
        long; GoogleCaptcha while a CAPTCHA waits for the user. captcha_solved(): True when the page that
        showed the CAPTCHA no longer does (the user solved it), False when it still does, None unknown."""
        lock = shared_files.FileLock(self.lock_path, LANE_WAIT)
        if not lock.acquire():
            raise GooglePaused(self.clock() + 60, 'another session has been using %s for %d s' % (self.name, LANE_WAIT),
                               self.name)
        try:
            now = self.clock()
            state = self.state()
            if state.get('captcha_since'):
                solved = captcha_solved() if captcha_solved else None
                if solved:
                    self.change(lambda s: s.pop('captcha_since', None))
                    self.log({'kind': 'captcha', 'outcome': 'solved by the user'})
                elif solved is False or now - state['captcha_since'] < state.get('captcha_pause', CAPTCHA_SECONDS):
                    raise GoogleCaptcha()   # still on its page: it waits for the user, however long
                else:
                    # the page that showed it is gone (its window was closed): after the pause, one careful try
                    self.change(lambda s: s.pop('captcha_since', None))
            if state.get('paused_until', 0) > now:
                raise GooglePaused(state['paused_until'], state.get('paused_reason') or 'a cool-down', self.name)
            if kind == 'lookup' and state.get('slow_until', 0) > now:
                raise GooglePaused(state['slow_until'], 'Google started making link lookups wait longer', self.name)
            recent = [t for t in state.get('recent') or [] if now - t < 3600]
            if len(recent) >= self.per_hour:
                raise GooglePaused(recent[0] + 3600, self.cap_reason(), self.name)
            spacing = self.spacing * (3 if state.get('slow_until', 0) > now else 1)
            wait = state.get('last', 0) + spacing - now
            if wait > 0:
                self.sleep(wait)
            steps = [t for t in state.get('recent_steps') or [] if now - t < 3600]
            turn = Turn(kind, what, tool, self, spacing, len(recent), len(steps))
            started = self.clock()
            try:
                yield turn
            except GoogleCaptcha:
                turn.outcome = 'captcha'
                raise
            except Exception as e:
                if turn.outcome == 'ok':
                    turn.outcome, turn.detail = 'failed', str(e).split('\n')[0][:160]
                raise
            finally:
                self._record(turn, started)
        finally:
            lock.release()

    def _record(self, turn, started):
        now = self.clock()

        def update(state):
            state['last'] = now
            state['recent'] = [t for t in state.get('recent') or [] if now - t < 3600] + [now] * max(1, turn.pages)
            if turn.steps or state.get('recent_steps'):
                state['recent_steps'] = [t for t in state.get('recent_steps') or [] if now - t < 3600] + [now] * turn.steps
            if turn.outcome == 'captcha':
                again = 'last_captcha' in state and now - state['last_captcha'] < 6 * 3600
                state['captcha_pause'] = min(LONGEST_PAUSE, state.get('captcha_pause', CAPTCHA_SECONDS) * 2) \
                    if again else CAPTCHA_SECONDS
                state['captcha_since'] = state['last_captcha'] = now
                state['captchas'] = state.get('captchas', 0) + 1
            elif turn.outcome == 'slowed':
                state['slow_until'] = now + SLOW_SECONDS
            elif turn.outcome == 'refused':
                again = 'last_refused' in state and now - state['last_refused'] < 6 * 3600
                pause = min(LONGEST_PAUSE, state.get('refused_pause', REFUSED_SECONDS) * 2) if again else REFUSED_SECONDS
                state.update(refused_pause=pause, last_refused=now, paused_until=now + pause,
                             paused_reason='Google answered with "unusual traffic"')
        self.change(update)
        self.log({'kind': turn.kind, 'what': (turn.what or '')[:200], 'tool': turn.tool, 'via': turn.via,
                  'pages': turn.pages, 'steps': turn.steps or None, 'outcome': turn.outcome, 'detail': turn.detail or None,
                  'seconds': round(now - started, 2)})

    def summary(self):
        """One line for session_status and health_check."""
        state, now = self.state(), self.clock()
        recent = [t for t in state.get('recent') or [] if now - t < 3600]
        parts = ['%d %s request%s in the last hour (limit %d), at least %g s apart' % (
            len(recent), self.name, '' if len(recent) == 1 else 's', self.per_hour, self.spacing)]
        if self.steps_per_hour:
            steps = [t for t in state.get('recent_steps') or [] if now - t < 3600]
            parts.append('%d step%s inside pages (limit %d)' % (len(steps), '' if len(steps) == 1 else 's',
                                                                 self.steps_per_hour))
        if state.get('captcha_since'):
            parts.append('a CAPTCHA has been waiting for the user since %s' % _clock_time(state['captcha_since']))
        if state.get('paused_until', 0) > now:
            parts.append('paused until %s (%s)' % (_clock_time(state['paused_until']), state.get('paused_reason')))
        if state.get('slow_until', 0) > now:
            parts.append('slowed down until %s' % _clock_time(state['slow_until']))
        if state.get('last_captcha'):
            parts.append('last CAPTCHA %s' % ago(now - state['last_captcha']))
        return '; '.join(parts)


def _clock_time(moment):
    return time.strftime('%H:%M', time.localtime(moment))


def ago(seconds):
    if seconds < 3600:
        return '%d min ago' % max(1, seconds // 60)
    if seconds < 2 * 86400:
        return '%.0f h ago' % (seconds / 3600)
    return '%d days ago' % (seconds // 86400)
