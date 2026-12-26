"""Google's ordinary web results (no network): one site's pages about something in a period - 'site:aqlame.com
"المادة 99"' with a date range. The News tab cannot keep to one site (site: switches it to web results) and
lists local opinion columns poorly; measured: the web search with site: and a 2026 range gave the six Aqlame
analyses of article 99 that the News tab had not. Each result: title, Google's link (looked up like a news link),
the site's name and address as shown, the date written before the snippet ("09‏/12‏/2026 —", "9 déc. 2026 —",
"Dec 9, 2026 —"), the snippet."""

import datetime
import re
from urllib.parse import quote, urlparse

from cuttings.research import text_dates
from cuttings.search import google_params

READ_JS = r"""
const out = [], seen = new Set();
for (const h of document.querySelectorAll('#rso a h3, #search a h3')) {
  const a = h.closest('a');
  if (!a || seen.has(a.href)) continue;
  seen.add(a.href);
  let box = a;
  for (let i = 0; i < 6 && box.parentElement; i++) {
    box = box.parentElement;
    if (box.matches('[data-hveid], [data-ved]') && box.innerText.length > a.innerText.length + 40) break;
  }
  const cite = box.querySelector('cite');
  out.push({link: a.href, title: h.innerText.trim(), cite: cite ? cite.innerText.trim() : '',
            text: (box.innerText || '').trim().slice(0, 1200)});
}
return out;
"""
EMPTY_JS = r"""return !!document.querySelector('#topstuff, #rso') && !document.querySelector('#rso a h3');"""
MARKS = re.compile('[\u200e\u200f\u202a-\u202e\u2066-\u2069]')
DATE_PREFIX = re.compile(r'^\s*(.{4,30}?)\s+[—–-]\s+')


def search_url(query, site=None, since=None, until=None, language=None, country=None):
    """The web search for query (on one site), published in since..until (dates; either may be None)."""
    words = ('site:%s %s' % (site, query)) if site else query
    url = 'https://www.google.com/search?q=%s%s' % (quote(words.encode('utf-8')), google_params.query_params(language, country))
    if since or until:
        first, last = since or datetime.date(1995, 1, 1), until or datetime.date.today()
        url += '&tbs=cdr:1,cd_min:%d/%d/%d,cd_max:%d/%d/%d' % (first.month, first.day, first.year,
                                                               last.month, last.day, last.year)
    return url


def site_of(cite, link):
    """The site's address: from the address Google shows ('https://aqlame.com › node'), else the link."""
    shown = MARKS.sub('', cite or '').split('›')[0].strip()
    host = urlparse(shown if '://' in shown else 'https://' + shown).hostname if shown else None
    host = host or urlparse(link or '').hostname or ''
    return re.sub(r'^www\.', '', host.lower())


def written_date(text, today=None):
    """The date Google writes before a result's snippet, or None."""
    for line in MARKS.sub('', text or '').split('\n'):
        found = DATE_PREFIX.match(line)
        if not found:
            continue
        dates = [d for d in text_dates.dates_in(found.group(1), today or datetime.date.today())
                 if d['precision'] == 'day']
        if dates:
            return dates[0]['date']
    return None


def parse(row, today=None):
    """A result record (title, link, source, site, published, snippet) from one row of READ_JS, or None."""
    if not row.get('title') or not row.get('link'):
        return None
    text = MARKS.sub('', row.get('text') or '')
    lines = [l.strip() for l in text.split('\n') if l.strip()]
    title_at = next((n for n, l in enumerate(lines) if l == row['title'].strip()), -1)
    after = lines[title_at + 1:] if title_at >= 0 else lines
    source = next((l for l in after if l != MARKS.sub('', row.get('cite') or '') and '›' not in l and
                   not DATE_PREFIX.match(l)), '')
    snippet_line = next((l for l in after if DATE_PREFIX.match(l)), '') or (after[-1] if after else '')
    published = written_date(text, today)
    return {'title': row['title'].strip(), 'google_link': row['link'], 'link': row['link'],
            'site': site_of(row.get('cite'), row['link']), 'source': source or site_of(row.get('cite'), row['link']),
            'published': (published + ' 00:00 UTC') if published else '',
            'snippet': DATE_PREFIX.sub('', snippet_line)[:300]}
