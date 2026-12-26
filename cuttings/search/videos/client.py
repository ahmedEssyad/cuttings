"""Searching Google Videos (or, with --short, its Short videos tab: YouTube Shorts, TikTok,
Instagram and Facebook Reels...) in Chrome, like the image search. Downloads use yt-dlp,
an optional dependency: pip install cuttings."""

import datetime
import re

from urllib.parse import quote

from cuttings.search import google_links, google_params
from cuttings.search.images.client import ImageSearch
from cuttings.search.videos import video_downloads


# YouTube sometimes answers yt-dlp's default player client with 403 Forbidden; these clients often work
YOUTUBE_RETRY_CLIENTS = ['web_safari', 'ios', 'tv']


def yt_dlp_age_days():
    """How many days old the installed yt-dlp is (its version is its release date), or None."""
    try:
        import yt_dlp
        released = datetime.date(*(int(part) for part in yt_dlp.version.__version__.split('.')[:3]))
        return (datetime.date.today() - released).days
    except Exception:
        return None


def yt_dlp_update_hint():
    age = yt_dlp_age_days()
    if age is not None and age > 30:
        return (' (yt-dlp is %d days old; sites change often, so update it: run the Cuttings install command again)' % age)
    return ''


DURATIONS = {'short': 'dur:s', 'medium': 'dur:m', 'long': 'dur:l'}  # <4 min, 4-20 min, >20 min
TIMES = {'past-hour': 'qdr:h', 'past-24-hours': 'qdr:d', 'past-7-days': 'qdr:w',
         'past-month': 'qdr:m', 'past-year': 'qdr:y'}
# Each video result holds its real address in a data-curl attribute (the result link
# itself is a google.com/goto redirect). Walk up from every result title to the
# smallest block holding exactly one such address.
EXTRACT_RESULTS_JS = google_links.CARD_PICTURE_JS + r"""
const out = [], seen = new Set();
for (const h3 of document.querySelectorAll('#rso h3, #search h3, #botstuff h3')) {
  let el = h3, node = null;
  while (el && el !== document.body) {
    const nodes = el.querySelectorAll('[data-curl]');
    if (nodes.length) {
      if (new Set(Array.from(nodes, n => n.getAttribute('data-curl'))).size === 1) node = nodes[0];
      break;
    }
    el = el.parentElement;
  }
  if (!node) continue;
  const url = node.getAttribute('data-curl');
  if (!url || seen.has(url)) continue;
  seen.add(url);
  out.push({title: h3.innerText.trim(), url: url,
            publisher: node.getAttribute('data-pubr') || '', picture: cardPicture(el),
            text: (el.innerText || '').replace(/\s+/g, ' ')});
}
return out;
"""
# The Short videos tab is a grid of cards without <h3> titles. A card holds its video either
# as a data-curl attribute (YouTube) or only as a google.com/goto link (Instagram, Facebook,
# TikTok, ...). Start from every such link and take the largest block around it that holds
# no other video: the whole card, whose lines are duration, title and "platform · channel".
EXTRACT_SHORTS_JS = google_links.CARD_PICTURE_JS + r"""
const out = [], seen = new Set();
const key = el => el.getAttribute('data-curl') || el.getAttribute('href');
const videos = '[data-curl], a[href*="/goto?url="]';
for (const node of document.querySelectorAll('#rso [data-curl], #rso a[href*="/goto?url="], #search [data-curl], #search a[href*="/goto?url="]')) {
  const id = key(node);
  if (!id || seen.has(id)) continue;
  let card = node;
  while (card.parentElement && card.parentElement !== document.body) {
    const ids = new Set(Array.from(card.parentElement.querySelectorAll(videos), key));
    if (ids.size > 1) break;
    card = card.parentElement;
  }
  // the same video can appear as data-curl and as a goto link in one card: count the card once
  const ids = Array.from(card.querySelectorAll(videos), key).concat([id]);
  if (ids.some(i => seen.has(i))) continue;
  ids.forEach(i => seen.add(i));
  const curl = card.querySelector('[data-curl]') || (node.hasAttribute('data-curl') ? node : null);
  const goto = card.querySelector('a[href*="/goto?url="]') || (node.tagName === 'A' ? node : null);
  out.push({url: curl ? curl.getAttribute('data-curl') : '',
            google_link: goto ? goto.href : '',
            publisher: curl ? (curl.getAttribute('data-pubr') || '') : '', picture: cardPicture(card),
            lines: card.innerText.split('\n').map(s => s.trim()).filter(Boolean)});
}
return out;
"""
DURATION_LINE = re.compile(r'^\d{1,2}(:\d{2}){1,2}$')


class VideoSearch(video_downloads.VideoDownloadMixin):
    def __init__(self):
        # browser handling, CAPTCHA detection and filename cleanup are shared with the image search
        self.images = ImageSearch()

    def build_search_url(self, search_term, duration=None, time_filter=None, safe_search=False, short=False,
                         language=None, country=None):
        url = 'https://www.google.com/search?q=' + quote(search_term.encode('utf-8')) + \
            ('&udm=short_vids' if short else '&udm=7') + google_params.query_params(language, country)
        tbs = [value for value in (DURATIONS.get(duration), google_params.time_tbs(time_filter)) if value]
        if tbs:
            url += '&tbs=' + ','.join(tbs)
        if safe_search:
            url += '&safe=active'
        return url

    # Turn the raw rows read from the results page into result records
    def parse_results(self, rows):
        results = []
        for row in rows:
            match = re.search(r'(?:^|\s)(\d{1,2}(?::\d{2}){1,2})(?=\s|$)', row.get('text', ''))
            results.append({'title': row.get('title', ''),
                            'url': row.get('url', ''),
                            'site': row.get('publisher', ''),
                            'duration': match.group(1) if match else '',
                            'picture': row.get('picture') or ''})
        return results

    # Turn the cards read from the Short videos tab into result records
    def parse_short_results(self, rows):
        results = []
        for row in rows:
            lines = row.get('lines', [])
            duration = next((line for line in lines if DURATION_LINE.match(line)), '')
            site, channel = row.get('publisher', ''), ''
            rest = [line for line in lines if line != duration]
            # "YouTube · The Verge" (platform and channel), or just the publisher for videos on
            # its own site ("The New York Times"): the line after the title
            source = next((line for line in rest if ' \u00b7 ' in line), '')
            if source:
                site, channel = [part.strip() for part in source.split(' \u00b7 ', 1)]
                rest.remove(source)
            title = max(rest, key=len) if rest else ''
            others = [line for line in rest if line != title]
            if not source and others:
                site = others[-1]
            results.append({'title': title, 'url': row.get('url') or row.get('google_link', ''),
                            'site': site, 'channel': channel, 'duration': duration,
                            'google_link': row.get('google_link', ''), 'picture': row.get('picture') or ''})
        return results

    # Google redirect links of short videos -> the videos' real addresses
    def resolve_short_links(self, results, arguments, browser):
        for result in results:
            if google_links.is_google_link(result['url']):
                result['url'] = google_links.resolve_link(result['url'], arguments['proxy'])
        if not arguments.get('resolve_in_browser', True):
            return  # the caller looks the rest up itself
        items = [{'link': r['url'], 'google_link': r['google_link']} for r in results]
        # yt-dlp needs real addresses, so when downloading every delay is waited out;
        # for a list of links, Google's links are kept once Google slows down a lot
        google_links.resolve_all_in_browser(browser, items, arguments['silent_mode'], 'videos',
                                            slow_after=20 if arguments['links_only'] else 300)
        for result, item in zip(results, items):
            result['url'] = item['link']

    # browser: an open browser to reuse for several searches (it is then not closed here)
    def search(self, search_term, limit, arguments, browser=None):
        url = self.build_search_url(search_term, arguments['duration'], arguments['time'], arguments['safe_search'],
                                    arguments['short'], arguments['language'], arguments['country'])
        extract = EXTRACT_SHORTS_JS if arguments['short'] else EXTRACT_RESULTS_JS
        parse = self.parse_short_results if arguments['short'] else self.parse_results
        show_browser = arguments['show_browser']
        own_browser = browser is None
        if own_browser:
            browser = self.images.start_browser(arguments['chromedriver'], show_browser,
                                                arguments['chrome_profile'], arguments['proxy'],
                                            arguments['language'])
        try:
            if not self.images.open_search_page(browser, url, show_browser, 300 if arguments['captcha_timeout'] is None else arguments['captcha_timeout']):
                return []
            rows = browser.execute_script(extract)
            if len(rows) < limit:
                # scroll only until enough results are loaded
                # (the Videos tab adds few results by scrolling: a short scroll, not up to 80 steps)
                self.images.scroll_results(browser, lambda b: len(b.execute_script(extract)) >= limit, max_steps=25)
                rows = browser.execute_script(extract)
            results = parse(rows)[:limit]
            if arguments['short']:
                self.resolve_short_links(results, arguments, browser)
            return results
        finally:
            if own_browser:
                browser.quit()
