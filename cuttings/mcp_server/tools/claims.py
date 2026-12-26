"""claims, check_script."""

import datetime
import json
import os
import re

from mcp.server.mcpserver.exceptions import ToolError

from cuttings.mcp_server import app, claim_sources, line_reports, profiles, state, transcripts
from cuttings.media import timed_words
from cuttings.research import claim_checks, claim_numbers, claim_words


def add_claims(new, project=None):
    """Add typed claims; one with the same entity, definition, as-of and source replaces the older one."""
    with state.session.files_lock:
        current = claim_sources.claims(project)
        for claim in new:
            claim = dict(claim)
            claim['value'] = claim['value'] if not isinstance(claim['value'], float) else round(claim['value'], 6)
            current = [c for c in current if not claim_checks.same_claim(c, claim)]
            taken = {c.get('id') for c in current}
            number = len(current) + 1
            while 'c%d' % number in taken:
                number += 1
            claim['id'] = 'c%d' % number
            claim['added'] = datetime.datetime.now().isoformat(timespec='seconds')
            current.append(claim)
        transcripts.write_text(os.path.join(state.session.project_dir(project=project), profiles.CLAIMS_FILE),
                    json.dumps(current, indent=2, ensure_ascii=False, default=app.json_default) + '\n')
    return current


@app.server.tool(structured_output=False)
def claims(action: str = 'list', entity: str | None = None, metric: str | None = None,
           definition: str | None = None, value: float | str | None = None, unit: str | None = None,
           as_of: str | None = None, source: str | None = None, source_url: str | None = None,
           note: str | None = None, id: str | None = None, written: str | None = None) -> str:
    """The project's typed claims: every number with its exact meaning, so a line cannot use the day's
    low as its close. stock_series and data_pack add theirs; add others (revenue, a market value...) from
    their source. action: list (entity filters) | add (entity, metric, definition, value, unit, as_of,
    source, source_url, note) | remove (id). definition: close, intraday_low, intraday_high, open,
    previous_close, day_change, day_change_pct, market_value, value (a figure as its source reports it), ...
    unit: USD, EUR, %, shares, ... as_of: when it was true (2026-10-30, or 2026-10-30 16:00 America/New_York).
    value can be written as the script says it: "€50 billion", "2030", "33%", "about a third" (kept as the
    written form next to the number, e.g. 33.33 %). A percent is a share (33%) unless its definition is a
    change (day_change_pct...) or the note says so (up/down/rose/fell): then it shows its sign (+21.00%)."""
    if action == 'add':
        missing = [k for k, v in (('entity', entity), ('definition', definition), ('value', value), ('as_of', as_of),
                                  ('source', source)) if v in (None, '')]
        if missing:
            raise ToolError('add needs %s (a number without its meaning, time and source is what this prevents).'
                            % ', '.join(missing))
        if unit == 'date':
            number, parsed_unit, shown = value, 'date', written or str(value)
        else:
            parsed = claim_numbers.parse_value(value)
            if parsed is None:
                raise ToolError('value %r is no figure: give a number ("50000000000"), a figure as written '
                                '("€50 billion", "33%%", "about a third"), or unit="date" for a date.' % (value,))
            number, parsed_unit, shown = parsed
            shown = written or (shown if not re.fullmatch(r'[-\d.]+', str(shown)) else None)
        percent = (unit or parsed_unit) == '%'
        change = claim_words.change_definition(definition) or bool(
            percent and re.search(claim_words.CHANGE_WORDS, '%s %s %s' % (value, note or '', metric or ''), re.I))
        told = []
        if change and percent and isinstance(number, (int, float)) and number > 0:
            sign = _sign_in_words(value, number, note, metric)
            if sign < 0:
                number = -number
                told.append('stored as %s: the %s says it fell' % (claim_checks.show({'value': number, 'unit': '%',
                                                                                     'change': True}, written=False),
                                                                    'value' if re.search(claim_words.FALL_WORDS, str(value), re.I)
                                                                    else 'note'))
            elif sign == 0:
                told.append('stored as +%s%%: the words say both a rise and a fall - give value="-%s%%" if it fell'
                            % (('%g' % number), '%g' % number))
        if definition not in claim_words.DEFINITIONS:
            told.append('definition %r is the project\'s own: check_script reads it as %s' % (
                definition, 'a change%s' % (' over ' + claim_words.claim_period({'definition': definition, 'metric': metric,
                                                                               'note': note})
                                          if claim_words.claim_period({'definition': definition, 'metric': metric, 'note': note})
                                          else '') if claim_words.change_definition(definition)
                else 'a figure as reported (like value)'))
        current = add_claims([dict((k, v) for k, v in {
            'entity': entity, 'metric': metric or 'value', 'definition': definition, 'value': number,
            'unit': unit or parsed_unit or '', 'as_of': as_of, 'source': source, 'source_url': source_url,
            'note': note or '', 'written': shown, 'change': change or None}.items() if v is not None)])
        return 'Added %s%s.\n%s' % (current[-1]['id'], ' (%s)' % '; '.join(told) if told else '', _claims_text(current, entity))
    if action == 'remove':
        with state.session.files_lock:
            current = [c for c in claim_sources.claims() if c.get('id') != id]
            transcripts.write_text(os.path.join(state.session.project_dir(), profiles.CLAIMS_FILE), json.dumps(current, indent=2, ensure_ascii=False, default=app.json_default) + '\n')
        return _claims_text(current, None)
    if action != 'list':
        raise ToolError('action is list, add or remove.')
    text = _claims_text(claim_sources.claims(), entity)
    noted = claim_sources.notes_claims()
    if noted:
        text += '\n\nFrom the notes (numbers with a named source; edit notes.md to change them):\n' + '\n'.join(
            '  %s %s (%s) [%s]' % (c['entity'] or '-', claim_checks.show(c), c['definition'], c['source'][:80])
            for c in noted)
    return text


def _sign_in_words(value, number, note, metric):
    """-1 when the words say the figure fell ("fell 19%", "a 19% decline"), 1 when they say it rose or say
    nothing, 0 when they say both and the figure is not placed in them. The value's own words first, then
    the note at the figure, then the metric."""
    for text in (str(value), note or ''):
        if not re.search(claim_words.FALL_WORDS + '|' + claim_numbers.RISE_WORDS, text, re.I):
            continue   # "19%" alone says nothing
        for found in claim_numbers.numbers(text):
            if found['unit'] == '%' and abs(found['value'] - number) < 1e-6:
                return -1 if claim_numbers.signed(text, found) < 0 else 1
    words = '%s %s' % (note or '', metric or '')
    falls = bool(re.search(claim_words.FALL_WORDS, words, re.I))
    rises = bool(re.search(claim_numbers.RISE_WORDS, words, re.I))
    return -1 if falls and not rises else 0 if falls and rises else 1


def _claims_text(current, entity):
    shown = [c for c in current if not entity or timed_words.fold(entity) in timed_words.fold(c.get('entity') or '')]
    if not shown:
        return 'No typed claims%s in project %s.' % (' for %s' % entity if entity else '', state.session.project)
    lines = ['%d typed claims (claims.json):' % len(shown)]
    for c in shown:
        raw = claim_checks.show(c, written=False)
        shown = '%s (%s)' % (c['written'], raw) if c.get('written') and c['written'] != raw else raw
        metric = c.get('metric') if c.get('metric') not in (None, '', 'value', c.get('definition')) else ''
        lines.append('%s  %s%s %s = %s  as of %s  [%s]%s' % (c.get('id'), c.get('entity'), ' - %s,' % metric if metric else '',
                                                             c.get('definition'), shown, c.get('as_of'), c.get('source'),
                                                             '  ' + c['note'] if c.get('note') else ''))
    return '\n'.join(lines)


# ------------------------------------------------------------------ does each line have the right evidence?
@app.server.tool(structured_output=False)
def check_script(lines: list[dict] | None = None, script: str | None = None, subject: str | None = None) -> str:
    """Check a script against its evidence before editing. lines: [{"text": "Intel closed at $65.76.",
    "assets": ["img-cq36", "clips/10.clip.mp4"]}, ...] (or script: plain text, one line per line, numbers
    only). Per line: each asset must show the line's entities (from check_assets / tag_asset) and be at
    least as specific as the profile wants; every number must be a typed claim with the meaning the line
    gives it (the day's low used as a close is flagged, with the right figure); an asset from another year
    than the line names is pointed out. subject: what lines that name no entity are about ("the quarter
    behind it..."); default the profile's entity when it has one."""
    if not lines and not script:
        raise ToolError('Give lines=[{"text": ..., "assets": [...]}] or script="...".')
    items = line_reports.items_of(lines, script)
    ctx = line_reports.context(subject)
    out, totals = [], {}
    for number, item in enumerate(items, 1):
        row = line_reports.check_row(number, item, ctx)
        text, problems = row['text'], row['problems']
        for severity, _ in problems:
            totals[severity] = totals.get(severity, 0) + 1
        out.append('%d. %s' % (number, text[:110]))
        for severity, message in problems:
            out.append('   %s %s' % ({'ok': 'ok  ', 'wrong': 'WRONG', 'unsure': '?   ', 'weak': 'weak', 'unsourced': 'no source',
                                       'other': 'CHECK', 'missing': 'missing', 'check': 'check', 'date': 'date'}.get(severity, severity),
                                      message))
        if not problems:
            out.append('   (nothing to check: no listed entity, number or asset)')
    head = 'Script check, project %s (wants %s evidence): %s' % (
        state.session.project, ctx.want, ', '.join('%d %s' % (n, k) for k, n in sorted(totals.items())) or 'nothing found')
    return '\n'.join([head] + out)
