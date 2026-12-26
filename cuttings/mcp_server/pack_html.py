"""The source pack's page: one self-contained file (no script, nothing loaded from the web), every text from the
web escaped, each text's direction found by the browser. The same page serves twice: to choose the shots
(with the results found for each line) and as the client's pack."""

from cuttings.mcp_server.story_board_html import b, e, src

WORDS = {'ready': 'Ready', 'look': 'Needs a look', 'missing': 'Missing'}
COUNTED = {'ready': 'ready', 'look': 'to look at', 'missing': 'missing something'}
RIGHTS = {'free': 'free to use', 'credit': 'credit needed', 'permission': 'ask permission', 'unknown': 'rights unknown'}
CSS = """
:root{--ink:#1c1b19;--muted:#6b675f;--line:#e4e0d8;--paper:#faf8f4;--card:#fff;--soft:#f1ede5;--ready:#2f6b4f;
--look:#8a5f00;--missing:#a83a22}
@media (prefers-color-scheme:dark){:root{--ink:#ece8e1;--muted:#a39d92;--line:#34312c;--paper:#151412;--card:#1d1c19;
--soft:#24221f;--ready:#7fc4a0;--look:#e2b54a;--missing:#ee8a70}}
*{box-sizing:border-box}body{margin:0 auto;max-width:1100px;padding:32px 24px;background:var(--paper);color:var(--ink);
font:16px/1.55 -apple-system,"Segoe UI",system-ui,"Noto Naskh Arabic","Geeza Pro",sans-serif}
h1{margin:0 0 6px;font-size:28px}a{color:inherit}.meta{color:var(--muted);font-size:13px}
.counts{display:flex;gap:18px;flex-wrap:wrap;margin:16px 0;font-weight:600}
.ready{color:var(--ready)}.look{color:var(--look)}.missing{color:var(--missing)}
.line{border-top:1px solid var(--line);padding:24px 0}.line h2{font-size:19px;line-height:1.45;margin:4px 0 10px}
.line p{margin:0 0 10px;max-width:70ch}.status{font-size:13px;font-weight:600}.problems{margin:6px 0 10px;padding-inline-start:20px;font-size:14px}
.shots{display:grid;grid-template-columns:repeat(auto-fill,minmax(210px,1fr));gap:14px;margin:12px 0}
.shot{background:var(--card);border:1px solid var(--line);border-radius:6px;overflow:hidden;font-size:13px}
.shot img,.shot video,.none{display:block;width:100%;height:150px;object-fit:contain;background:var(--soft)}
.none{display:grid;place-items:center;color:var(--muted)}.shot div.text{padding:8px 10px;overflow-wrap:anywhere}
.shot .problems{font-size:12px;padding-inline-start:16px;margin-bottom:0}
.figures{font-size:14px;margin:10px 0;padding-inline-start:20px}h3{font-size:13px;color:var(--muted);margin:16px 0 0}
footer{border-top:1px solid var(--line);padding-top:16px;color:var(--muted);font-size:13px}
@media print{.line{break-inside:avoid}}
"""


def _link(url, text):
    if str(url or '').startswith(('http://', 'https://')):
        return '<a href="%s" target="_blank" rel="noopener noreferrer">%s</a>' % (e(url), text)
    return text


def _problems(found):
    said = dict.fromkeys((p['level'], p['text']) for p in found)
    return '<ul class="problems">%s</ul>' % ''.join('<li class="%s" dir="auto">%s</li>' % (level, e(text))
                                                    for level, text in said) if said else ''


def _shot(shot, naming):
    shown = shot.get('shown')
    if not shown:
        picture = '<span class="none">%s</span>' % ('not in the pack' if not naming else 'no preview')
    elif shown.lower().endswith(('.mp4', '.mov', '.webm', '.m4v', '.mkv')):
        picture = '<video src="%s" controls muted preload="metadata"></video>' % src(shown)
    else:
        picture = '<img src="%s" alt="%s" loading="lazy">' % (src(shown), e(shot['title']))
    by = ' · '.join(b(v) for v in (shot['author'], shot['site'], str(shot['date'])[:10]) if v)
    caption = '<p dir="auto"><strong>%s</strong></p>' % e(shot['caption']) if shot.get('caption') else ''
    return '<div class="shot">%s<div class="text">%s%s<div dir="auto">%s</div><div class="meta">%s<br>%s%s</div>%s</div></div>' % (
        picture, '<strong>%s</strong>' % e(shot['ref']) if naming else '', caption,
        _link(shot['page'], e((shot['title'] or 'source')[:110])), by, e(RIGHTS[shot['rights']]),
        ' · ' + e(shot['how']) if shot.get('how') else '', _problems(shot.get('problems') or []))


def _line(row, choosing, article):
    # an article's section has a heading (or none) and paragraphs; a script's line is its own heading
    text = ''.join('<p dir="auto">%s</p>' % e(p) for p in row['text'].split('\n')) if article else ''
    heading = (row['title'] or 'Opening' if row['number'] == 1 else row['title']) if article else row['text']
    out = ['<section class="line" id="line-%d"><span class="status %s">%s</span> <span class="meta">%s %d · %d %s%s '
           'needed</span>%s%s' % (
               row['number'], row['status'], WORDS[row['status']], 'Section' if article else 'Line', row['number'], row['need'],
               'picture' if article else 'shot', '' if row['need'] == 1 else 's',
               '<h2 dir="auto">%s</h2>' % e(heading) if heading else '', text)]
    theirs = [id(p) for shot in row['shots'] for p in shot['problems']]      # said on the shot itself
    out.append(_problems([p for p in row['problems'] if id(p) not in theirs]))
    if row['shots']:
        out.append('<div class="shots">%s</div>' % ''.join(_shot(s, choosing) for s in row['shots']))
    if row['claims']:
        out.append('<ul class="figures">%s</ul>' % ''.join('<li dir="auto"><strong>%s</strong> %s, as of %s: %s</li>' % (
            e(c['value']), e(' '.join(v for v in (c['entity'], c['meaning'].replace('_', ' ')) if v)), e(c['as_of'] or '?'),
            _link(c['url'], e(c['source'] or 'source'))) for c in row['claims']))
    if choosing and row['paused']:
        out.append('<p class="look">The search for this line is not finished: %s</p>' % e(row['paused'][:300]))
    if choosing and row['candidates']:
        out.append('<h3>To choose from%s</h3><div class="shots">%s</div>' % (
            ' (suggested: %s)' % e(', '.join(map(str, row['suggested']))) if row['suggested'] else '',
            ''.join(_shot(c, True) for c in row['candidates'])))
    return ''.join(out) + '</section>'


def render(facts, choosing=False):
    counts = ''.join('<span class="%s">%d %s</span>' % (level, facts['counts'][level], word) for level, word in COUNTED.items())
    article = facts.get('kind') == 'article'
    how = ('<p>Tell Claude which shots to use, for example "line 3: use img-12", or "take the suggestions".</p>' if choosing else
           '<p>Files are in the media folder, named by line. sources.csv lists every source; credits.txt is ready to paste.</p>')
    return ('<!DOCTYPE html><html lang="%s"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, '
            'initial-scale=1"><title>%s - source pack</title><style>%s</style></head><body><header><h1 dir="auto">%s</h1>'
            '<div class="meta">%s, %s</div><div class="counts">%s</div>%s</header>%s<footer>"Ready" means that enough shots were '
            'found to fit the line, and that each figure in it has a recorded source. Statements without a number in '
            'digits are not checked here. The rights shown are what the source states: they are not legal advice or a permission.'
            '</footer></body></html>') % (
        e(facts['language']), e(facts['subject']), CSS, e(facts['subject']),
        'Choosing the shots' if choosing else 'Source pack', e(facts['made']), counts, how,
        ''.join(_line(row, choosing, article) for row in facts['lines']))
