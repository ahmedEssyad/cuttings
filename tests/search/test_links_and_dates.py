"""Google's redirect links looked up patiently, and news dates."""

import datetime
import io
import threading
import unittest

from cuttings.search import google_links
from cuttings.search.news.client import NewsSearch


class FakeGoogle:
    """Answers like Google: a waiting page (<meta refresh> N s) for the first address, then a redirect."""

    def __init__(self, replies):
        self.replies, self.asked = list(replies), []

    def open(self, request, data=None, timeout=None):
        self.asked.append(request.full_url)
        kind, value = self.replies.pop(0)
        if kind == 'wait':
            return io.BytesIO(('<html><head><meta content="%d;url=/goto?url=NEXT" http-equiv="refresh">'
                               % value).encode())
        headers = {'Location': value}
        raise google_links.HTTPError(request.full_url, 302, 'Found', headers, None)


class TestPatientLookup(unittest.TestCase):
    LINK = 'https://www.google.com/goto?url=FIRST'

    def test_waits_as_long_as_google_asks_then_follows(self):
        google, slept = FakeGoogle([('wait', 9), ('redirect', 'https://www.ft.com/content/x')]), []
        self.assertEqual(google_links.resolve_patiently(self.LINK, opener=google, sleep=slept.append),
                         ('https://www.ft.com/content/x', 9))
        self.assertEqual(slept, [9])
        self.assertEqual(google.asked[1], 'https://www.google.com/goto?url=NEXT')

    def test_direct_redirect_too_long_a_wait_and_cancel(self):
        self.assertEqual(google_links.resolve_patiently(self.LINK, opener=FakeGoogle([('redirect', 'https://a.org/x')])),
                         ('https://a.org/x', 0))
        slept = []
        self.assertEqual(google_links.resolve_patiently(self.LINK, opener=FakeGoogle([('wait', 90)]), max_wait=60,
                                                        sleep=slept.append), (self.LINK, 0))
        self.assertEqual(slept, [])  # not waited: Google asked for too long
        cancel = threading.Event()
        cancel.set()
        self.assertEqual(google_links.resolve_patiently(self.LINK, opener=FakeGoogle([('wait', 3)]), cancel=cancel)[0], self.LINK)


class TestNewsDates(unittest.TestCase):

    def test_date_from_googles_timestamp_in_any_language(self):
        rows = [{'link': 'https://www.google.com/goto?url=a', 'title': 'ترمب يجني 15 مليون دولار', 'ts': 1795521089,
                 'lines': ['الجزيرة نت', 'ترمب يجني 15 مليون دولار', 'حقق الرئيس...', '.', 'قبل 4 ساعات']}]
        result = NewsSearch().parse_results(rows)[0]
        self.assertEqual(result['published'], '2026-11-24 11:51 UTC')
        self.assertEqual(result['age'], 'قبل 4 ساعات')  # as Google wrote it, no longer '?'

    def test_age_from_the_time(self):
        now = datetime.datetime(2026, 11, 24, 16, 0, tzinfo=datetime.timezone.utc)
        age = NewsSearch.age_of
        self.assertEqual(age(now - datetime.timedelta(hours=3, minutes=5), now), '3 hours ago')
        self.assertEqual(age(now - datetime.timedelta(days=15), now), '2 weeks ago')
        self.assertEqual(age(now, now), 'just now')
