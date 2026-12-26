"""Credits for a video description, a LinkedIn post or a TikTok comment."""

import re
from urllib.parse import urlparse

from cuttings.media import timed_words


# ------------------------------------------------------------------ credits
def _host(url):
    host = urlparse(url or '').netloc.lower()
    return host[4:] if host.startswith('www.') else host


TITLE_PARTS = re.compile(r'\s+(?:\||\u2013|\u2014|-|\u00b7|::|\u00bb)\s+')


def clean_title(title, site='', url=''):
    """A page title without the site's name and sections: "Crawling | Google Search Central |
    Documentation | Google for Developers" -> "Crawling". Everything after the first " | " goes (sections);
    a trailing " - Site" goes only when it is the site, so a dash inside a headline stays."""
    title = re.sub(r'\s+', ' ', title or '').strip()
    if ' | ' in title:
        first = title.split(' | ')[0].strip()
        if len(first) >= 8:
            title = first
    host = _host(url).split('.')
    names = {timed_words.fold(site), timed_words.fold(' '.join(host[:-1])), timed_words.fold(host[0] if host else '')} - {''}
    while True:
        parts = TITLE_PARTS.split(title)
        if len(parts) < 2:
            return title
        last = timed_words.fold(parts[-1])
        if not last or not any(last in name or name in last for name in names) or len(title) - len(parts[-1]) < 8:
            return title
        title = title[:title.rfind(parts[-1])].rstrip(' |-\u2013\u2014\u00b7:\u00bb')


def host(entry):
    """The site an entry was downloaded from (its page's, else its file's)."""
    return _host(entry.get('page') or entry.get('source_url'))


def same_place(entry, origin):
    """True when the origin search_by_picture found is the site the entry was downloaded from."""
    if origin.get('kind') == 'source':
        return True
    if origin.get('address'):
        theirs, ours = _host(origin['address']), host(entry)
        return theirs == ours or theirs.endswith('.' + ours) or ours.endswith('.' + theirs)
    return timed_words.fold(origin.get('site') or '') == timed_words.fold(entry.get('site') or '')


def origin_credit(entry):
    """('Origin, via the download site', origin name, via) when search_by_picture found that a picture comes
    from elsewhere than its download site: only a likely origin on the subject's own site or an agency (an
    earliest dated copy alone is no one to credit). Else None."""
    origin = (entry.get('picture_search') or {}).get('origin') or {}
    if entry.get('type') != 'image' or origin.get('kind') not in ('own', 'agency') or \
            origin.get('confidence') != 'likely' or same_place(entry, origin):
        return None
    name = origin.get('owner') or origin.get('site') or _host(origin.get('address'))
    via = entry.get('site') or host(entry)
    return ('%s, via %s' % (name, via), name, via) if name else None


def credit_sources(entries):
    """One credit per source, in the order first used: [{'kind', 'name', 'title', 'url', 'date', 'license',
    'platform'}]. Clips and transcripts credit the video they come from; repeated sources are merged."""
    sources, seen = [], {}
    for entry in entries or []:
        kind = entry.get('type')
        if kind not in ('image', 'video', 'clip', 'screenshot', 'quote', 'headline', 'data', 'logo'):
            continue
        url = entry.get('page') if kind == 'image' and entry.get('page') else entry.get('source_url')
        if not url:
            continue
        key = url.split('#')[0].rstrip('/')
        if key in seen:
            continue
        site = _host(url)
        if kind in ('video', 'clip'):
            platform_name = entry.get('site') or entry.get('platform') or site
            name = entry.get('channel') or platform_name
            kind = 'video'
        else:
            platform_name = None
            name = entry.get('site') or entry.get('author') or site
            if kind in ('image', 'logo') and entry.get('author') and entry.get('site'):
                name = '%s / %s' % (entry['author'], entry['site'])  # a Commons author is the one to credit
            if origin_credit(entry):         # the picture's origin, not only the site it was downloaded from
                name = origin_credit(entry)[0]
            kind = {'screenshot': 'page', 'quote': 'page', 'headline': 'page', 'data': 'data'}.get(kind, 'image')
        title = entry.get('headline') or entry.get('title') or entry.get('page_title') or ''
        if kind != 'video':
            title = clean_title(title, entry.get('site') or '', url)
        credit = {'kind': kind, 'name': (name or site).strip(), 'title': title.strip(),
                  'url': url, 'date': entry.get('published') or '', 'license': entry.get('license_hint') or '',
                  'platform': platform_name if platform_name and platform_name != name else ''}
        seen[key] = credit
        sources.append(credit)
    return sources


def credits_text(sources, style='txt', limit=150):
    """Credits written for a video description (txt), a LinkedIn post, or a TikTok comment (at most limit
    characters: names only, '+N more' when they do not all fit)."""
    if not sources:
        return ''
    if style == 'tiktok':
        names = []
        for source in sources:
            if source['name'] and source['name'] not in names:
                names.append(source['name'])
        text = 'Sources: ' + ', '.join(names)
        shown = len(names)
        while len(text) > limit and shown > 1:
            shown -= 1
            text = 'Sources: %s +%d more' % (', '.join(names[:shown]), len(names) - shown)
        return text[:limit]
    if style == 'linkedin':
        lines = ['Sources:']
        for source in sources:
            detail = source['name'] + (' (%s)' % source['platform'] if source['platform'] else '')
            if source['title']:
                detail += ': "%s"' % source['title']
            if source['date']:
                detail += ', %s' % source['date']
            lines.append('- %s %s' % (detail, source['url']))
        return '\n'.join(lines)
    groups = (('video', 'Videos'), ('page', 'Articles and pages'), ('image', 'Images'), ('data', 'Data'))
    lines = []
    for kind, heading in groups:
        part = [s for s in sources if s['kind'] == kind]
        if not part:
            continue
        lines.append(heading + ':')
        for source in part:
            detail = source['name'] + (', %s' % source['platform'] if source['platform'] else '')
            if source['title']:
                detail = '"%s" - %s' % (source['title'], detail)
            if source['date']:
                detail += ', %s' % source['date']
            lines.append('- %s\n  %s' % (detail, source['url']) + ('\n  Licence: %s' % source['license']
                                                                    if source['license'] else ''))
        lines.append('')
    return '\n'.join(lines).strip()
