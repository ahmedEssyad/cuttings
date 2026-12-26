"""Searching Google News in Chrome and capturing each article as one full-page PNG."""

import datetime
import re
import time

from urllib.parse import quote

from cuttings.search import google_links, google_params
from cuttings.search.images.client import ImageSearch
from cuttings.search.news import article_saving


TIMES = {'past-hour': 'qdr:h', 'past-24-hours': 'qdr:d', 'past-7-days': 'qdr:w',
         'past-month': 'qdr:m', 'past-year': 'qdr:y'}
# --deep searches all of these (time range, newest first) and merges the results
DEEP_SEARCHES = [(None, False), (None, True), ('past-24-hours', True), ('past-7-days', False),
                 ('past-month', False), ('past-year', False)]
DEEP_PAGES_PER_SEARCH = 10
# Articles already saved to a folder are listed in this file, so reruns skip them
SAVED_RECORD_FILE = ".saved_urls.txt"
# Each news result is a link (a google.com/goto redirect) holding the source name,
# the headline (role=heading), the snippet and the age, one per line.
EXTRACT_RESULTS_JS = google_links.CARD_PICTURE_JS + r"""
const out = [], seen = new Set();
for (const a of document.querySelectorAll('#rso a[href*="/goto?url="], #rso a[href*="/url?"]')) {
  const heading = a.querySelector('[role="heading"]');
  if (!heading || seen.has(a.href)) continue;
  seen.add(a.href);
  const stamp = a.querySelector('[data-ts]');  // publication time (Unix seconds), in every language
  out.push({link: a.href, title: heading.innerText.trim(), ts: stamp ? Number(stamp.getAttribute('data-ts')) : null,
            picture: cardPicture(a),
            lines: a.innerText.split('\n').map(s => s.trim()).filter(Boolean)});
}
return out;
"""
# "31 minutes ago", "2 weeks ago", "1 day ago", or a date such as "Nov 11, 2026"
AGE_PATTERN = re.compile(r'^(\d+\s+\w+\s+ago|\w{3}\s+\d{1,2},\s+\d{4}|\d{1,2}\s+\w{3}\s+\d{4})$')


def date_range(since, until):
    """Google's custom date range (tbs cdr) for the News tab, from two dates. Measured: July 2018 asked, 7 of 7
    results from July 2018."""
    return 'cdr:1,cd_min:%d/%d/%d,cd_max:%d/%d/%d' % (since.month, since.day, since.year, until.month, until.day, until.year)


class NewsSearch(article_saving.ArticleSavingMixin):
    def __init__(self):
        # browser handling, CAPTCHA detection and file name cleanup are shared with the image search
        self.images = ImageSearch()

    # (Google's News tab has no site filter any more: 'site:' in the query and the
    # as_sitesearch parameter both switch the search to the normal web results)
    def build_search_url(self, search_term, time_filter=None, sort_by_date=False, safe_search=False,
                         language=None, country=None):
        url = 'https://www.google.com/search?q=' + quote(search_term.encode('utf-8')) + '&tbm=nws' + \
            google_params.query_params(language, country)
        # a time range (past-week...) or a period of dates (date_range: 'cdr:1,cd_min:...,cd_max:...')
        period = time_filter if str(time_filter or '').startswith('cdr:') else google_params.time_tbs(time_filter)
        tbs = [value for value in (period, 'sbd:1' if sort_by_date else None) if value]
        if tbs:
            url += '&tbs=' + ','.join(tbs)
        if safe_search:
            url += '&safe=active'
        return url

    # Turn the raw rows read from the results page into result records
    def parse_results(self, rows):
        results = []
        for row in rows:
            lines = [line for line in row.get('lines', []) if line not in ('.', '·')]
            title = row.get('title', '')
            age = next((line for line in reversed(lines) if AGE_PATTERN.match(line)), '')
            published = ''
            if row.get('ts'):
                stamp = datetime.datetime.fromtimestamp(int(row['ts']), datetime.timezone.utc)
                published = stamp.strftime('%Y-%m-%d %H:%M UTC')
            source = lines[0] if lines and lines[0] != title else ''
            after_title = lines[lines.index(title) + 1:] if title in lines else []
            snippet = next((line for line in after_title if line != age), '')
            if not age and lines and lines[-1] not in (title, source, snippet):
                age = lines[-1]  # written in another language ("قبل 4 ساعات")
            if not age and row.get('ts'):
                age = self.age_of(stamp)
            results.append({'title': title, 'source': source, 'age': age, 'snippet': snippet, 'published': published,
                            'google_link': row.get('link', ''), 'picture': row.get('picture') or ''})
        return results

    @staticmethod
    def age_of(stamp, now=None):
        """'3 hours ago', '2 days ago' from a UTC datetime."""
        seconds = ((now or datetime.datetime.now(datetime.timezone.utc)) - stamp).total_seconds()
        for size, unit in ((86400 * 7, 'week'), (86400, 'day'), (3600, 'hour'), (60, 'minute')):
            if seconds >= size:
                count = int(seconds // size)
                return '%d %s%s ago' % (count, unit, '' if count == 1 else 's')
        return 'just now'

    # Google's result links are google.com/goto redirects (see google_links)
    def resolve_link(self, link, proxy=None):
        return google_links.resolve_link(link, proxy)

    def is_google_link(self, url):
        return google_links.is_google_link(url)

    def resolve_in_browser(self, browser, link, timeout=30):
        return google_links.resolve_in_browser(browser, link, timeout)

    # Results of one Google News search, following up to max_pages result pages
    def search_pages(self, url, limit, arguments, browser, max_pages):
        results, pages = [], 0
        while url and len(results) < limit and pages < max_pages:
            if pages:
                time.sleep(2)  # pace the result pages
            if not self.images.open_search_page(browser, url, arguments['show_browser'],
                                                300 if arguments['captcha_timeout'] is None else arguments['captcha_timeout']):
                break
            pages += 1
            known = set(r['google_link'] for r in results)
            new = [r for r in self.parse_results(browser.execute_script(EXTRACT_RESULTS_JS))
                   if r['google_link'] not in known]
            if not new:
                break
            results.extend(new)
            # the News tab has pages instead of endless scrolling
            url = browser.execute_script("const n = document.querySelector('#pnnext'); return n ? n.href : null;")
        return results

    # The same story found twice (other search, other page) has another Google link,
    # so duplicates are recognised by source and headline
    def story_key(self, result):
        normalize = lambda text: re.sub(r'\W+', ' ', (text or '').lower()).strip()
        return normalize(result['source']) + '|' + normalize(result['title'])

    def search(self, search_term, limit, arguments, browser):
        if arguments['deep']:
            searches = DEEP_SEARCHES
            if arguments['time']:  # keep the chosen time range, newest first and most relevant
                searches = [(arguments['time'], False), (arguments['time'], True)]
            max_pages = DEEP_PAGES_PER_SEARCH
        else:
            searches = [(arguments['time'], arguments['sort_by_date'])]
            max_pages = (limit // 10) + 3
        # every search gets a share of the limit (with room for duplicates), so --deep covers
        # all time ranges instead of stopping after the first search
        share = limit if len(searches) == 1 else int(limit * 1.5 / len(searches)) + 5
        found_per_search, seen = [], set()
        for time_filter, newest_first in searches:
            url = self.build_search_url(search_term, time_filter, newest_first, arguments['safe_search'],
                                        arguments['language'], arguments['country'])
            found = self.search_pages(url, share, arguments, browser, max_pages)
            new = [r for r in found if self.story_key(r) not in seen]
            seen.update(self.story_key(r) for r in new)
            found_per_search.append(new)
            if arguments['deep'] and not arguments['silent_mode']:
                label = (time_filter or 'any time') + (', newest first' if newest_first else '')
                print("  %-28s %3d results, %3d new" % (label + ':', len(found), len(new)))
        # take turns between the searches, so the list mixes recent and older coverage
        results = []
        for position in range(max([len(f) for f in found_per_search] or [0])):
            results.extend(f[position] for f in found_per_search if position < len(f))
        results = results[:limit]

        for result in results:
            result['link'] = self.resolve_link(result['google_link'], arguments['proxy'])
        # the same article can still appear under two headlines
        unique, links = [], set()
        for result in results:
            if result['link'] in links and not self.is_google_link(result['link']):
                continue
            links.add(result['link'])
            unique.append(result)
        results = unique

        if arguments['links_only'] and arguments.get('resolve_in_browser', True):
            # (when saving screenshots, these are resolved on the way to the article instead)
            google_links.resolve_all_in_browser(browser, results, arguments['silent_mode'], 'articles')
        for result in results:
            result['resolved'] = not self.is_google_link(result['link'])
        if not arguments['silent_mode'] and arguments['deep']:
            sources = set(r['source'] for r in results if r['source'])
            print("Found %d different articles from %d sources." % (len(results), len(sources)))
        return results
