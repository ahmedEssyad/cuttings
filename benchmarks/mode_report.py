"""The browser-modes benchmark report: one table per measure, in report.md."""

import os
import statistics

from benchmarks import browser_modes, mode_suites


def summary(values):
    values = [v for v in values if v is not None]
    if not values:
        return '-'
    if len(values) == 1:
        return '%g' % values[0]
    return '%g (%g-%g)' % (round(statistics.median(values), 1), min(values), max(values))


def report(rows, env, folder):
    lines = ['# Browser mode benchmark', '', '- Date: %(date)s' % env, '- OS: %(os)s' % env,
             '- Chrome: %(chrome)s' % env, '']
    starts = [r for r in rows if r['suite'] == 'start']
    rendering = [r for r in rows if r['suite'] == 'rendering']
    google = [r for r in rows if r['suite'] == 'google']

    # difference from the visible screenshot of the same page and round; visible vs visible = noise floor
    shots = dict(((r['mode'], r['page'], r['rep']), r['shot']) for r in rendering if r.get('shot'))
    for r in rendering:
        reference = shots.get(('visible', r['page'], r['rep']))
        if r.get('shot') and reference and r['mode'] != 'visible':
            r['diff_vs_visible'] = round(mode_suites.difference(r['shot'], reference), 1)
    # pages differ in how much they change between loads (a news homepage more than an article),
    # so the noise floor is measured per page
    noise = {}
    for page in browser_modes.PAGES:
        reps = sorted(rep for (mode, p, rep) in shots if mode == 'visible' and p == page)
        noise[page] = [round(mode_suites.difference(shots[('visible', page, a)], shots[('visible', page, b)]), 1)
                       for a, b in zip(reps, reps[1:])]

    lines += ['## Start and focus', '', '| Mode | Start (s) | Took focus at start | Took focus during pages |',
              '|---|---|---|---|']
    for mode in browser_modes.MODES:
        s = [r for r in starts if r['mode'] == mode and 'error' not in r]
        took = sum(1 for r in s if 'chrome' in r.get('frontmost_after', '').lower())
        pages = [r for r in rendering if r['mode'] == mode]
        took_pages = sum(1 for r in pages if 'chrome' in r.get('frontmost_after', '').lower())
        lines.append('| %s | %s | %d of %d | %d of %d |' % (mode, summary([r['start_s'] for r in s]), took, len(s),
                                                           took_pages, len(pages)))

    lines += ['', '## Rendering (median, range over rounds)', '',
              'Diff vs visible: mean absolute pixel difference (0-255) of the top 4000 px, against the visible '
              "mode's screenshot of the same page and round. For the visible rows it is the noise floor: visible "
              'against visible in another round (how much the page itself changes).', '',
              '| Mode | Page | Errors | Page in view | Lazy images loaded | Height | Seconds | Detail | Diff vs visible | Other |',
              '|---|---|---|---|---|---|---|---|---|---|']
    for mode in browser_modes.MODES:
        for page in browser_modes.PAGES:
            group = [r for r in rendering if r['mode'] == mode and r['page'] == page]
            if not group:
                continue
            errors = sum(1 for r in group if 'error' in r)
            in_view = sum(1 for r in group if r.get('visibility') == 'visible')
            lazy = [r['lazy_images'][0] / max(1, r['lazy_images'][1]) for r in group if r.get('lazy_images')]
            other = ''
            if page == 'article':
                other = 'quote highlighted %d of %d' % (sum(1 for r in group if r.get('quote_highlighted')), len(group))
            elif page == 'social-post':
                other = 'post found %d of %d' % (sum(1 for r in group if r.get('post_found')), len(group))
            lines.append('| %s | %s | %d | %d of %d | %s | %s | %s | %s | %s | %s |' % (
                mode, page, errors, in_view, len(group),
                summary([round(100 * x) for x in lazy]) + ('%' if lazy else ''),
                summary([r.get('page_height') for r in group]), summary([r.get('seconds') for r in group]),
                summary([r.get('detail') for r in group]),
                ('noise ' + summary(noise.get(page, []))) if mode == 'visible'
                else summary([r.get('diff_vs_visible') for r in group]), other))

    lines += ['', '## Google image searches', '', '| Mode | Results | CAPTCHAs | Not run | Seconds | Says headless |',
              '|---|---|---|---|---|---|']
    for mode in browser_modes.MODES:
        group = [r for r in google if r['mode'] == mode]
        if not group:
            continue
        found = [r['result'] for r in group if isinstance(r.get('result'), int)]
        lines.append('| %s | %d of %d searches (median %s images) | %d | %d | %s | %s |' % (
            mode, len(found), len(group), summary(found), sum(1 for r in group if r.get('result') == 'CAPTCHA'),
            sum(1 for r in group if str(r.get('result', '')).startswith('not run')),
            summary([r.get('seconds') for r in group]),
            ', '.join(sorted(set(str(r.get('says_headless')) for r in group if 'says_headless' in r)))))
    lines += ['', 'Small samples: Google results depend on the network, the account and the time of day. '
              'Run again on other days and networks before generalising.']
    path = os.path.join(folder, 'report.md')
    with open(path, 'w') as f:
        f.write('\n'.join(lines) + '\n')
    return path
