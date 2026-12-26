"""Signed-in sites: which site an address is on, what the tool refuses to open, the sites' check and login
pages, and the session read from Chrome's cookie file (names and dates only) - no network, no Chrome."""

import os
import shutil
import sqlite3
import tempfile
import time
import unittest

from cuttings.browser import accounts, google_lane


class TestSites(unittest.TestCase):

    def test_names_and_aliases(self):
        self.assertEqual(accounts.site_key('X'), 'x')
        self.assertEqual(accounts.site_key('twitter'), 'x')
        self.assertEqual(accounts.site_key('FB'), 'facebook')
        self.assertIsNone(accounts.site_key('instagram'))

    def test_which_site_an_address_is_on(self):
        self.assertEqual(accounts.site_of('https://x.com/nasa/status/1'), 'x')
        self.assertEqual(accounts.site_of('https://mobile.twitter.com/nasa'), 'x')
        self.assertEqual(accounts.site_of('https://m.facebook.com/nasa/posts/1'), 'facebook')
        self.assertEqual(accounts.site_of('https://fb.watch/abc/'), 'facebook')
        self.assertIsNone(accounts.site_of('https://notx.com/a'))
        self.assertIsNone(accounts.site_of('https://myfacebook.com.example.org/'))

    def test_pages_that_act_for_the_account_are_refused(self):
        for url in ('https://x.com/compose/post', 'https://x.com/messages', 'https://x.com/settings/account',
                    'https://twitter.com/intent/tweet?text=hi', 'https://x.com/i/flow/login', 'https://x.com/logout',
                    'https://x.com/i/bookmarks'):
            self.assertTrue(accounts.refused_address('x', url), url)
        for url in ('https://www.facebook.com/stories/123', 'https://www.facebook.com/messages/t/1',
                    'https://www.facebook.com/sharer/sharer.php?u=x', 'https://www.facebook.com/story.php?id=1'):
            self.assertTrue(accounts.refused_address('facebook', url), url)

    def test_posts_profiles_and_search_are_read(self):
        for url in ('https://x.com/nasa/status/1867', 'https://x.com/nasa', 'https://x.com/search?q=launch&f=live',
                    'https://x.com/i/web/status/1867', 'https://x.com/messagesbot'):
            self.assertEqual(accounts.refused_address('x', url), '', url)
        self.assertEqual(accounts.refused_address('facebook', 'https://www.facebook.com/NASA/posts/1'), '')
        self.assertIn('not on X', accounts.refused_address('x', 'https://www.facebook.com/NASA'))

    def test_checkpoints_and_login_walls(self):
        self.assertTrue(accounts.checkpoint('x', 'https://x.com/account/access'))
        self.assertTrue(accounts.checkpoint('x', 'https://x.com/home', '<h1>Your account is locked.</h1>'))
        self.assertFalse(accounts.checkpoint('x', 'https://x.com/nasa/status/1', '<article>launch</article>'))
        self.assertTrue(accounts.checkpoint('facebook', 'https://www.facebook.com/checkpoint/828281030927956/'))
        self.assertTrue(accounts.login_wall('x', 'https://x.com/i/flow/login?redirect_after_login=%2Fnasa'))
        self.assertFalse(accounts.login_wall('x', 'https://x.com/nasa'))
        self.assertTrue(accounts.login_wall('facebook', 'https://www.facebook.com/login/?next=x'))


class TestSession(unittest.TestCase):

    def test_signed_in_needs_every_session_cookie_unexpired_on_the_site(self):
        now = 1_800_000_000
        x = [{'domain': '.x.com', 'name': 'auth_token', 'value': 'v', 'expires': now + 3600}]
        self.assertTrue(accounts.signed_in('x', x, now))
        self.assertFalse(accounts.signed_in('x', [dict(x[0], expires=now - 1)], now))
        self.assertFalse(accounts.signed_in('x', [dict(x[0], domain='.evilx.com')], now))
        self.assertFalse(accounts.signed_in('x', [dict(x[0], value='')], now))
        facebook = [{'domain': '.facebook.com', 'name': 'c_user', 'value': '1', 'expires': -1}]
        self.assertFalse(accounts.signed_in('facebook', facebook, now))            # xs missing
        facebook.append({'domain': '.facebook.com', 'name': 'xs', 'value': '2', 'expires': now + 60})
        self.assertTrue(accounts.signed_in('facebook', facebook, now))

    def test_only_the_sites_cookies_go_to_a_download(self):
        cookies = [{'domain': '.x.com', 'name': 'auth_token'}, {'domain': 'api.twitter.com', 'name': 'ct0'},
                   {'domain': '.bank.example', 'name': 'session'}, {'domain': '.facebook.com', 'name': 'xs'}]
        self.assertEqual([c['name'] for c in accounts.site_cookies('x', cookies)], ['auth_token', 'ct0'])

    def make_profile(self, rows, where=('Default', 'Network', 'Cookies')):
        profile = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, profile)
        path = os.path.join(profile, *where)
        os.makedirs(os.path.dirname(path))
        connection = sqlite3.connect(path)
        connection.execute('CREATE TABLE cookies (host_key TEXT, name TEXT, value TEXT, encrypted_value BLOB, '
                           'expires_utc INTEGER)')
        for host, name, unix in rows:
            chrome = int((unix + accounts.CHROME_EPOCH) * 1e6) if unix else 0
            connection.execute("INSERT INTO cookies VALUES (?, ?, '', x'00', ?)", (host, name, chrome))
        connection.commit()
        connection.close()
        return profile

    def test_stored_session_from_names_and_dates_without_chrome(self):
        now = time.time()
        later = now + 86400 * 365
        profile = self.make_profile([('.x.com', 'auth_token', later), ('.x.com', 'ct0', later)])
        self.assertAlmostEqual(accounts.stored_session('x', profile), later, delta=1)
        self.assertIsNone(accounts.stored_session('facebook', profile))
        expired = self.make_profile([('.x.com', 'auth_token', now - 10)], ('Default', 'Cookies'))
        self.assertIsNone(accounts.stored_session('x', expired))
        browser_session = self.make_profile([('.facebook.com', 'c_user', 0), ('.facebook.com', 'xs', later)])
        self.assertEqual(accounts.stored_session('facebook', browser_session), 0)
        self.assertIsNone(accounts.stored_session('x', tempfile.gettempdir() + '/cuttings-no-profile'))


class TestLaneName(unittest.TestCase):

    def test_a_sites_lane_speaks_of_the_site(self):
        home = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, home)
        clock = [1000.0]
        lane = google_lane.GoogleLane(home, spacing=0, per_hour=1, clock=lambda: clock[0], sleep=lambda s: None,
                                      name='X', cap_setting='CUTTINGS_X_PER_HOUR')
        with lane.turn('read', 'https://x.com/a'):
            pass
        with self.assertRaises(google_lane.GooglePaused) as paused:
            with lane.turn('read', 'https://x.com/b'):
                pass
        self.assertIn('No X request now', paused.exception.message())
        self.assertIn('1 X requests an hour', paused.exception.message())
        self.assertIn('CUTTINGS_X_PER_HOUR', paused.exception.message())
        self.assertIn('No Google request now', google_lane.GooglePaused(0, 'x').message())   # Google's unchanged
