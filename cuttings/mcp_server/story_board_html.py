"""The storyboard page's HTML: one self-contained file (no script, nothing loaded from the web), every text from
the web escaped, each text block's direction found by the browser (dir=auto: Arabic and French side by side)."""

import html
from urllib.parse import quote

CSS = """
:root{--ink:#1c1b19;--muted:#6b675f;--line:#e4e0d8;--paper:#faf8f4;--card:#fff;--accent:#b4462b;--soft:#f1ede5;
--ok:#2f6b4f;--warn:#9a6a00}
@media (prefers-color-scheme:dark){:root{--ink:#ece8e1;--muted:#a39d92;--line:#34312c;--paper:#151412;--card:#1d1c19;
--accent:#e0795c;--soft:#24221f;--ok:#7fc4a0;--warn:#e2b54a}}
*{box-sizing:border-box}body{margin:0;background:var(--paper);color:var(--ink);font:15px/1.55 -apple-system,
"Segoe UI",system-ui,"Noto Naskh Arabic","Geeza Pro",sans-serif}
header{padding:40px 48px 24px;border-bottom:1px solid var(--line)}header h1{margin:0 0 6px;font-size:30px;
letter-spacing:-.01em}header p{margin:0;color:var(--muted)}
nav{position:sticky;top:0;z-index:2;background:var(--paper);border-bottom:1px solid var(--line);padding:10px 48px;
display:flex;gap:22px;flex-wrap:wrap}nav a{color:var(--muted);text-decoration:none;font-size:14px}
nav a:hover{color:var(--ink)}nav b{color:var(--ink);font-weight:600;margin-left:4px}
section{padding:32px 48px;border-bottom:1px solid var(--line)}h2{font-size:20px;margin:0 0 18px}
.empty{color:var(--muted);font-style:italic}
.timeline{position:relative;margin-left:120px}.timeline:before{content:"";position:absolute;left:-21px;top:4px;
bottom:4px;width:2px;background:var(--line)}
.event{position:relative;margin:0 0 26px}.event:before{content:"";position:absolute;left:-26px;top:7px;width:12px;
height:12px;border-radius:50%;background:var(--accent)}
.date{position:absolute;left:-140px;width:100px;text-align:right;color:var(--muted);font-variant-numeric:tabular-nums;
font-size:13px;top:3px}
.what{font-size:16px;font-weight:600}.kind{display:inline-block;font-size:11px;text-transform:uppercase;
letter-spacing:.06em;color:var(--muted);border:1px solid var(--line);border-radius:3px;padding:0 5px;margin-right:6px}
.chips{display:flex;gap:8px;flex-wrap:wrap;margin:8px 0}.chip{display:flex;align-items:center;gap:7px;
background:var(--soft);border-radius:20px;padding:3px 10px 3px 3px;font-size:13px}.chip .role{color:var(--muted)}
.face{width:28px;height:28px;border-radius:50%;object-fit:cover;background:var(--line)}
.noface{width:28px;height:28px;border-radius:50%;background:var(--line);display:inline-block}
.sources{display:flex;gap:10px;flex-wrap:wrap;margin-top:6px}
.src{background:var(--card);border:1px solid var(--line);border-radius:6px;padding:8px 10px;max-width:340px;font-size:13px}
.src a,.lead a{color:inherit}.src .meta,.meta{color:var(--muted);font-size:12px}
.thumbs{display:flex;gap:6px;margin-top:6px;flex-wrap:wrap}.thumbs img{height:72px;border-radius:4px;border:1px solid var(--line)}
.people{display:grid;grid-template-columns:repeat(auto-fill,minmax(260px,1fr));gap:14px}
.person{background:var(--card);border:1px solid var(--line);border-radius:8px;padding:14px;display:flex;gap:12px}
.person img,.person .noface{width:64px;height:64px;border-radius:8px;object-fit:cover;flex:none}
.person h3{margin:0 0 2px;font-size:15px}.person ul{margin:6px 0 0;padding-left:16px;font-size:13px;color:var(--muted)}
.question{margin-bottom:28px}.question h3{font-size:16px;margin:0 0 12px}
.voices{display:grid;grid-template-columns:repeat(auto-fill,minmax(300px,1fr));gap:14px}
.voice{background:var(--card);border:1px solid var(--line);border-radius:8px;padding:14px}
.voice .who{display:flex;align-items:center;gap:8px;font-weight:600;margin-bottom:8px}
.pos{border-left:3px solid var(--line);padding:4px 0 4px 10px;margin:8px 0}.pos.latest{border-color:var(--accent)}
.pos q{display:block;font-size:15px;margin:4px 0;quotes:"«" "»"}.stance{font-weight:600}
.tag{font-size:11px;border-radius:3px;padding:0 5px;margin-left:6px}.tag.latest{background:var(--accent);color:#fff}
.tag.changed{border:1px solid var(--warn);color:var(--warn)}
.findings li{margin:6px 0}.findings .k{display:inline-block;min-width:110px;font-size:12px;text-transform:uppercase;
letter-spacing:.05em;color:var(--warn)}
.leads{columns:2 360px;column-gap:28px}.year{break-inside:avoid;margin-bottom:16px}.year h3{margin:0 0 6px;font-size:14px;
color:var(--muted)}.lead{display:flex;gap:8px;margin:6px 0;break-inside:avoid;font-size:13px}
.lead img{width:56px;height:40px;object-fit:cover;border-radius:3px;flex:none}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(200px,1fr));gap:12px}
.item{background:var(--card);border:1px solid var(--line);border-radius:6px;overflow:hidden;font-size:12px}
.item img,.item video{width:100%;height:130px;object-fit:cover;display:block;background:var(--soft)}
.item div{padding:6px 8px}
footer{padding:20px 48px;color:var(--muted);font-size:12px}
@media (max-width:700px){header,section,nav,footer{padding-left:18px;padding-right:18px}.timeline{margin-left:24px}
.date{position:static;text-align:left;display:block}}
"""


def e(value):
    return html.escape(str(value if value is not None else ''), quote=True)


def src(path):
    return quote(path) if path else ''


def b(value):
    """A name, a site or a role isolated inside its line: Arabic beside dates and Latin keeps both in order."""
    return '<bdi>%s</bdi>' % e(value)


def _face(path, cls='face'):
    return '<img class="%s" src="%s" alt="">' % (cls, src(path)) if path else '<span class="noface"></span>'


def _source(source):
    title = '<a href="%s" target="_blank" rel="noopener noreferrer" dir="auto">%s</a>' % (e(source['url']), e(source['title'] or source['site'])) \
        if source.get('url') else '<span dir="auto">%s</span>' % e(source['title'] or source['site'])
    pictures = [c for c in source.get('captures') or [] if c.get('file') and not c.get('video')]
    thumbs = ''.join('<img src="%s" alt="" title="%s">' % (src(c['file']), e(c['title'])) for c in pictures[:4])
    if not thumbs and source.get('thumb'):
        thumbs = '<img src="%s" alt="">' % src(source['thumb'])
    return '<div class="src">%s<div class="meta">%s%s</div>%s</div>' % (
        title, b(source['site']), ' · ' + e(source['published']) if source.get('published') else '',
        '<div class="thumbs">%s</div>' % thumbs if thumbs else '')


def _events(data):
    if not data['events']:
        return '<p class="empty">No events in the story map yet: story(action="add_event", ...).</p>'
    out = ['<div class="timeline">']
    for event in data['events']:
        chips = ''.join('<span class="chip">%s%s%s</span>' % (
            _face(p['photo']), b(p['name']), ' <span class="role">· %s</span>' % ', '.join(b(r) for r in p['roles'])
            if p['roles'] else '') for p in event['people'])
        out.append('<div class="event" id="%s"><span class="date">%s</span><div class="what" dir="auto">%s%s</div>%s'
                   '<div class="sources">%s</div></div>' % (
                       e(event['id']), e(event['date']), '<span class="kind">%s</span>' % e(event['kind']) if event['kind'] else '',
                       e(event['what']), '<div class="chips">%s</div>' % chips if chips else '',
                       ''.join(_source(s) for s in event['sources'])))
    return ''.join(out) + '</div>'


def _people(data):
    if not data['people']:
        return '<p class="empty">No people in the story map yet.</p>'
    cards = []
    for person in data['people']:
        roles = ''.join('<li>%s <span>(%s to %s)</span></li>' % (b(r['role']), e(r.get('since') or '?'),
                                                                            e(r.get('until') or 'now'))
                        for r in person.get('roles') or [])
        cards.append('<div class="person">%s<div><h3>%s</h3><div class="meta">%s</div>%s</div></div>' % (
            _face(person.get('photo'), ''), b(person['name']), ' / '.join(b(a) for a in person.get('also') or []),
            '<ul>%s</ul>' % roles if roles else '<div class="meta">roles not recorded</div>'))
    return '<div class="people">%s</div>' % ''.join(cards)


def _positions(data):
    if not data['questions']:
        return '<p class="empty">No positions yet: story(action="add_position", ...) with their exact words.</p>'
    out = []
    for question in data['questions']:
        voices = []
        for voice in question['voices']:
            items = ''.join('<div class="pos%s"><span class="meta">%s</span><span class="tag latest">%s</span>%s'
                            '<div class="stance" dir="auto">%s</div><q dir="auto">%s</q><div class="meta">%s · %s</div></div>' % (
                                ' latest' if p['latest'] else '', e(p['date']), 'latest' if p['latest'] and len(voice['positions']) > 1 else '',
                                '<span class="tag changed">changed</span>' if p.get('changed') else '', e(p['stance']),
                                e(p['quote']), b(p['words']), b(p['source']['site'])) for p in voice['positions'])
            items = items.replace('<span class="tag latest"></span>', '')
            voices.append('<div class="voice"><div class="who">%s%s</div>%s</div>' % (
                _face(voice['photo']), b(voice['name']), items))
        out.append('<div class="question"><h3 dir="auto">%s</h3><div class="voices">%s</div></div>' % (
            e(question['question']), ''.join(voices)))
    return ''.join(out)


def _findings(data):
    if not data['findings']:
        return '<p class="meta">Nothing to ask: views are the latest known, roles fit their dates, events have two sources.</p>'
    return '<ul class="findings">%s</ul>' % ''.join('<li><span class="k">%s</span> <span dir="auto">%s</span></li>' % (
        e(f['kind']), e(f['text'])) for f in data['findings'])


def _leads(data):
    if not data['leads']:
        return '<p class="empty">Every article the searches found is in the story map.</p>'
    years = {}
    for lead in data['leads']:
        years.setdefault(lead['published'][:4] or 'undated', []).append(lead)
    out = ['<div class="leads">']
    for year in sorted(years):
        rows = ''.join('<div class="lead">%s<div><div dir="auto">%s</div><div class="meta">%s · %s · %s</div></div></div>' % (
            '<img src="%s" alt="">' % src(l['thumb']) if l['thumb'] else '',
            '<a href="%s" target="_blank" rel="noopener noreferrer">%s</a>' % (e(l['url']), e(l['title'])) if l['url'] else e(l['title']),
            e(l['id']), b(l['site']), e(l['published'])) for l in years[year])
        out.append('<div class="year"><h3>%s</h3>%s</div>' % (e(year), rows))
    more = '<p class="meta">... and %d more.</p>' % data['more_leads'] if data['more_leads'] else ''
    return ''.join(out) + '</div>' + more


def _material(data):
    if not data['material']:
        return '<p class="empty">No pictures, captures or clips in the project yet.</p>'
    items = []
    for m in data['material']:
        shown = ('<video src="%s" preload="metadata" controls muted></video>' % src(m['file']) if m['video']
                 else '<img src="%s" alt="" loading="lazy">' % src(m['file']))
        items.append('<div class="item">%s<div><b>%s</b> %s<br><span class="meta">%s · %s</span></div></div>' % (
            shown, e(m['kind']), b((m['title'] or '')[:90]), e(m['id']), b(m['site'] or '')))
    return '<div class="grid">%s</div>' % ''.join(items)


def render(data):
    counts = [('timeline', 'Timeline', len(data['events'])), ('people', 'People', len(data['people'])),
              ('views', 'Who said what', sum(len(v['positions']) for q in data['questions'] for v in q['voices'])),
              ('check', 'To check', len(data['findings'])), ('leads', 'Leads', len(data['leads']) + data['more_leads']),
              ('material', 'Material', len(data['material']))]
    nav = ''.join('<a href="#%s">%s<b>%d</b></a>' % (anchor, label, n) for anchor, label, n in counts)
    sections = [('timeline', 'Timeline - oldest first, each person with the role they had then', _events(data)),
                ('people', 'People', _people(data)),
                ('views', 'Who said what - in their exact words, in time order', _positions(data)),
                ('check', 'To check before the script relies on it', _findings(data)),
                ('leads', 'Leads - found by the searches, not in the story map yet', _leads(data)),
                ('material', 'Material collected', _material(data))]
    body = ''.join('<section id="%s"><h2>%s</h2>%s</section>' % (a, e(t), c) for a, t, c in sections)
    return ('<!DOCTYPE html><html lang="%s"><head><meta charset="utf-8"><meta name="viewport" '
            'content="width=device-width, initial-scale=1"><title>%s - storyboard</title><style>%s</style></head><body>'
            '<header><h1 dir="auto">%s</h1><p>Storyboard of the project %s, %s. Texts, quotes and headlines come from '
            'web sources: information only.</p></header><nav>%s</nav>%s<footer>Made by cuttings from the '
            "project's story map, searches and files. Nothing on this page is loaded from the web.</footer></body></html>") % (
        e(data['language']), e(data['subject']), CSS, e(data['subject']), e(data['project']), e(data['today']), nav, body)
