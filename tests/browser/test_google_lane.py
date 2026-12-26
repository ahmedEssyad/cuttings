"""The Google lane: turns, pacing, cool-downs, lookups in the Google browser."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

import pytest

pytest.importorskip('mcp')

from cuttings.browser import google_chrome, google_lane  # noqa: E402


class Clock(object):
    def __init__(self, now=1000.0):
        self.now, self.slept = now, []

    def time(self):
        return self.now

    def sleep(self, seconds):
        self.slept.append(round(seconds, 2))
        self.now += seconds


class LaneTest(unittest.TestCase):

    def setUp(self):
        self.home = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.home)
        self.clock = Clock()
        self.lane = google_lane.GoogleLane(self.home, spacing=5, per_hour=4, clock=self.clock.time, sleep=self.clock.sleep)

    def request(self, outcome='ok', kind='search', **kw):
        with self.lane.turn(kind, 'q', 'test', **kw) as turn:
            turn.outcome = outcome
        return turn


class TestLane(LaneTest):

    def test_requests_are_spaced_and_logged(self):
        self.request()
        self.request()
        self.clock.now += 20
        self.request()
        self.assertEqual(self.clock.slept, [5])
        lines = [json.loads(l) for l in open(os.path.join(self.home, 'log.jsonl'))]
        self.assertEqual([(l['kind'], l['outcome']) for l in lines], [('search', 'ok')] * 3)

    def test_hourly_limit_pauses_without_sending(self):
        for _ in range(4):
            self.request()
        with self.assertRaises(google_lane.GooglePaused) as paused:
            self.request()
        self.assertIn('limit of 4', paused.exception.reason)
        self.clock.now += 3601
        self.request()   # an hour later it is free again

    def test_captcha_blocks_every_request_until_solved(self):
        self.request('captcha')
        with self.assertRaises(google_lane.GoogleCaptcha):
            self.request(captcha_solved=lambda: False)   # still on the page: nothing is sent
        self.assertEqual(len(open(os.path.join(self.home, 'log.jsonl')).readlines()), 1)
        self.request(captcha_solved=lambda: True)        # the user solved it
        self.assertIn('solved by the user', open(os.path.join(self.home, 'log.jsonl')).read())

    def test_a_captcha_still_on_its_page_waits_for_the_user_however_long(self):
        self.request('captcha')
        self.clock.now += 3 * 24 * 3600
        with self.assertRaises(google_lane.GoogleCaptcha):
            self.request(captcha_solved=lambda: False)   # days later: still nothing is loaded over it
        self.assertEqual(len(open(os.path.join(self.home, 'log.jsonl')).readlines()), 1)

    def test_a_captcha_whose_window_was_closed_waits_an_hour_then_longer_the_next_time(self):
        self.request('captcha')
        self.clock.now += 3599
        with self.assertRaises(google_lane.GoogleCaptcha):
            self.request(captcha_solved=lambda: None)    # its page is gone, unsolved
        self.clock.now += 2
        self.request('captcha', captcha_solved=lambda: None)   # one careful try after the hour: a CAPTCHA again
        self.assertEqual(self.lane.state()['captcha_pause'], 7200)

    def test_slowed_lookups_pause_and_searches_slow_down(self):
        self.request('slowed', kind='lookup')
        with self.assertRaises(google_lane.GooglePaused):
            self.request(kind='lookup')
        self.clock.now += 1
        self.clock.slept.clear()
        self.request()
        self.assertEqual(self.clock.slept, [14])   # 3 x 5 s apart while slowed

    def test_unusual_traffic_pauses_everything(self):
        self.request('refused')
        with self.assertRaises(google_lane.GooglePaused) as paused:
            self.request()
        self.assertIn('unusual traffic', paused.exception.reason)

    def test_pages_inside_one_turn_are_paced_and_counted(self):
        with self.lane.turn('search', 'deep news', 'test') as turn:
            turn.next_page()
            turn.next_page()
        self.assertEqual(self.clock.slept, [5, 5])
        self.assertEqual(len(self.lane.state()['recent']), 3)
        with self.assertRaises(google_lane.GooglePaused):
            with self.lane.turn('search', 'more', 'test') as turn:
                turn.next_page()   # the 5th request of the hour (limit 4)

    def test_summary(self):
        self.request()
        self.assertIn('1 Google request in the last hour (limit 4)', self.lane.summary())

    def test_two_processes_take_turns(self):
        code = ('import sys, time; sys.path.insert(0, %r); from cuttings.browser import google_lane as g; '
                'lane = g.GoogleLane(%r, spacing=0)\nwith lane.turn("search", "other process"):\n    time.sleep(1.5)'
                % (os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), self.home))
        other = subprocess.Popen([sys.executable, '-c', code])
        self.addCleanup(other.wait)
        deadline = time.time() + 10
        while not os.path.exists(os.path.join(self.home, 'lane.lock')) and time.time() < deadline:
            time.sleep(0.05)
        time.sleep(0.4)
        lane = google_lane.GoogleLane(self.home, spacing=0)
        started = time.time()
        with lane.turn('search', 'this process'):
            waited = time.time() - started
        self.assertGreater(waited, 0.5)


class TestSteps(LaneTest):

    def setUp(self):
        LaneTest.setUp(self)
        self.lane.steps_per_hour, self.lane.steps_setting = 3, 'CUTTINGS_X_STEPS_PER_HOUR'

    def test_steps_have_their_own_budget_and_are_logged(self):
        with self.lane.turn('read', 'album', 'test') as turn:
            turn.next_step(2)
            turn.next_step(2)
        self.assertEqual(turn.pages, 1)
        self.assertEqual(self.clock.slept, [2, 2])
        line = json.loads(open(os.path.join(self.home, 'log.jsonl')).read().splitlines()[-1])
        self.assertEqual((line['pages'], line['steps']), (1, 2))
        self.assertIn('2 steps inside pages (limit 3)', self.lane.summary())
        with self.lane.turn('read', 'album', 'test') as turn:
            turn.next_step(2)
            with self.assertRaises(google_lane.GooglePaused) as paused:
                turn.next_step(2)
        self.assertIn('CUTTINGS_X_STEPS_PER_HOUR', paused.exception.reason)

    def test_without_a_steps_budget_a_step_is_a_page(self):
        self.lane.steps_per_hour = None
        with self.lane.turn('read', 'album', 'test') as turn:
            turn.next_step(2)
        self.assertEqual((turn.pages, turn.steps), (2, 0))


class FakeDriver(object):
    """Page.navigate / getNavigationHistory / Runtime.evaluate of a tab, from a script of pages."""

    def __init__(self, pages):
        self.pages, self.current, self.navigated = pages, 'about:blank', []

    def execute_cdp_cmd(self, name, params):
        if name == 'Page.navigate':
            self.navigated.append(params['url'])
            self.current = self.pages.get(params['url'], {}).get('lands', params['url'])
            return {}
        if name == 'Page.getNavigationHistory':
            page = self.pages.get(self.current, {})
            if page.get('then') and time.time() >= page.setdefault('at', time.time()) + page.get('after', 0):
                self.current = page['then']
            return {'currentIndex': 0, 'entries': [{'url': self.current}]}
        if name == 'Runtime.evaluate':
            return {'result': {'value': self.pages.get(self.current, {}).get('meta', '')}}
        return {}


class TestLookupInTheBrowser(unittest.TestCase):

    def resolve(self, pages, link='https://www.google.com/goto?url=1'):
        browser = google_chrome.GoogleBrowser(google_lane.GoogleLane(tempfile.mkdtemp()))
        driver = FakeDriver(pages)
        with mock.patch.object(time, 'sleep'):
            return browser.resolve(driver, link, 60), driver

    def test_redirect_found_and_page_not_loaded(self):
        (url, outcome), driver = self.resolve({'https://www.google.com/goto?url=1': {'lands': 'https://www.dw.com/a'}})
        self.assertEqual((url, outcome), ('https://www.dw.com/a', 'ok'))
        self.assertEqual(driver.navigated[-1], 'about:blank')   # stopped there, its page left

    def test_waiting_page_too_long_is_google_saying_slow_down(self):
        (url, outcome), _ = self.resolve({'https://www.google.com/goto?url=1': {'meta': '35;url=/goto?url=1&w=2'}})
        self.assertEqual(outcome, 'slowed')

    def test_short_wait_is_waited_out(self):
        (url, outcome), _ = self.resolve({'https://www.google.com/goto?url=1': {
            'meta': '3;url=/goto?url=1&w=1', 'then': 'https://www.reuters.com/x', 'after': 0}})
        self.assertEqual((url, outcome), ('https://www.reuters.com/x', 'ok'))

    def test_captcha_page_is_left_for_the_user(self):
        (url, outcome), driver = self.resolve({'https://www.google.com/goto?url=1': {
            'lands': 'https://www.google.com/sorry/index?continue=x'}})
        self.assertEqual(outcome, 'captcha')
        self.assertNotIn('about:blank', driver.navigated)


class TestKeeperStarts(unittest.TestCase):

    def test_keeper_module_runs_from_the_package_parent(self):
        """The keeper is started with python -m from PACKAGE_PARENT: the package must import from there."""
        from cuttings.browser import google_chrome
        done = subprocess.run([sys.executable, '-c', 'import cuttings.browser.google_keeper'],
                              cwd=google_chrome.PACKAGE_PARENT, capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stderr)
