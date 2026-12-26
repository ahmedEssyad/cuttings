"""Claims from the claims file, the notes and stock data."""

import json
import os
import re

from cuttings.mcp_server import profiles, project_notes, state
from cuttings.research import claim_numbers, claim_words, line_evidence, stocks


# ------------------------------------------------------------------ typed claims
def claims(project=None):
    try:
        with open(os.path.join(state.session.project_dir(project=project), profiles.CLAIMS_FILE), encoding='utf-8') as f:
            found = json.load(f)
        return found if isinstance(found, list) else []
    except (IOError, OSError, ValueError):
        return []


AS_OF = re.compile(r'\b(?:Q[1-4]|H[12]|FY)\s?\d{4}\b|\b\d{4}-\d{2}-\d{2}\b|\b\d{1,2} (?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|'
                   r'Nov|Dec)[a-z]*(?: \d{4})?\b|\b(?:19|20)\d{2}\b|\b(?:Q[1-4]|H[12])\b', re.I)
NUMBERS_SECTION = r'number|figure|fact|data|chiffre|donn[ée]e|fait|أرقام|رقم|حقائق|بيانات'
NOT_USED = r'not used|unused|do not use|don.t use|rejected|disputed|unverified|retracted|ignore[ds]?\b|' \
           r'non utilis|pas utilis|à ne pas|rejet|لم يستخدم|لا تستخدم|غير مستخدم|مرفوض'


def _notes_sections(text):
    """[(heading, [lines])] of a notes file."""
    sections, heading = [], ''
    for line in text.splitlines():
        if line.startswith('#'):
            heading = line.lstrip('#').strip()
            sections.append((heading, []))
        elif sections:
            sections[-1][1].append(line)
        else:
            sections.append(('', [line]))
    return sections


def _nearest_date(body, number):
    """The date that goes with one number of a line: one right after it ("139.63 on 30 Jun 2026"), else the
    nearest before it in the same clause ("close 25 Nov 2025 35.83"), else None."""
    after = re.match(r'\s*(?:on|at|in|le|au|في)?\s*(%s)' % AS_OF.pattern, body[number['end']:number['end'] + 30], re.I)
    if after:
        return after.group(1)
    clause_start = max([0] + [m.end() for m in re.finditer(r'[;→|]| vs\.? ', body[:number['start']])])
    before = [m for m in AS_OF.finditer(body[clause_start:number['start']])]
    return before[-1].group(0) if before else None


def notes_claims(project=None):
    """Typed claims from the numbers in the project's notes: bullet lines that give a figure and name their
    source in brackets ("- Q3 revenue $16.5B, up 21% (Reuters, AP). 25 Nov"). Read fresh every time. Only the
    numbers section(s) when the notes have one ("Numbers checked"); lines that say a figure is not used,
    rejected or disputed are left out. Each number gets its own date and sign ("down 12%" is -12%)."""
    text = project_notes.read_notes(project) or ''
    sections = _notes_sections(text)
    numbered = [s for s in sections if s[0] and re.search(NUMBERS_SECTION, s[0], re.I)]
    lines = [l for _, ls in (numbered or sections) for l in ls]
    entities = profiles.project_entities(project=project)
    made = []
    for line in lines:
        line = line.strip()
        if not line.startswith(('-', '*', '•')) or re.search(NOT_USED, line, re.I):
            continue
        body = line.lstrip('-*• ').strip()
        # a date closing the line (". 25 Nov") is when the note was checked, not when the fact was true
        checked = re.search(r'[.;]\s*(%s)\s*\.?$' % AS_OF.pattern, body, re.I)
        if checked:
            body = body[:checked.start()] + '.'
        sources = [g.strip() for g in re.findall(r'\(([^()]*[^\W\d_][^()]*)\)', body) if len(g.strip()) > 2]
        found = claim_numbers.numbers(body)
        if not sources or not found:
            continue
        named = line_evidence.line_entities(body, entities) if entities else []
        entity = named[0]['name'] if named else (entities[0]['name'] if len(entities) == 1 else '')
        line_date = AS_OF.search(re.sub(r'\([^()]*\)', ' ', body))
        previous_end, seen = 0, set()
        for number in found:
            meanings = claim_numbers.wording(body, number, previous_end)
            value = claim_numbers.signed(body, number, previous_end)
            previous_end = number['end']
            as_of = _nearest_date(body, number) or (line_date.group(0) if line_date else 'see note')
            key = round(value, 6)  # the same value twice in a line ("65.76" and "$65.76") is one fact
            if key in seen:
                if number['unit']:
                    for claim in made:
                        if claim['note'] == body[:300] and round(claim['value'], 6) == key and not claim['unit']:
                            claim['unit'] = number['unit']
                continue
            seen.add(key)
            definition = sorted(meanings)[0] if meanings and len(meanings) == 1 else 'value'
            source = '; '.join(dict.fromkeys(re.sub(claim_words.NUMBER.pattern, ' ', src, flags=re.I).strip(' ,;~') or src
                                             for src in sources))
            inside = [m for m in re.finditer(r'\(([^()]*)\)', body) if m.start() < number['start'] < m.end()]
            if inside:  # a figure in the brackets is that source's own figure ("TweakTown $16.51B")
                chunk = next((c for c in re.split(r'[,;]', inside[0].group(1)) if number['written'].strip('~ ') in c),
                             inside[0].group(1))
                cleaned = re.sub(claim_words.NUMBER.pattern, ' ', chunk, flags=re.I).strip(' ,;~×')
                source = cleaned if re.search(r'[^\W\d_]{2,}', cleaned) else source
            what = next((c for c in re.split(r'[,;→=]|\(|\)', body) if number['written'].strip('~ ') in c), body)
            what = re.sub(r'^\s*c\d+\s+', '', what).strip(' .~')
            made.append({'entity': entity, 'metric': 'from notes', 'definition': definition, 'value': value,
                         'unit': number['unit'], 'as_of': as_of, 'source': re.sub(r'\s+', ' ', source)[:200],
                         'source_url': None, 'note': body[:300], 'origin': 'notes', 'what': what[:90],
                         'checked': checked.group(1) if checked else None, 'written': number['written'],
                         'change': bool(number['unit'] == '%' and meanings and 'day_change_pct' in meanings)})
    return made


def all_claims(project=None):
    return claims(project) + notes_claims(project)


def stock_claims(symbol, name, info, change, meta, single_day):
    """Typed claims from stock_series: the day's open, high, low (with their times), close and change."""
    entity = '%s (%s)' % (name, symbol) if name else symbol
    zone = info.get('timezone') or ''
    source, url = stocks.SOURCE, stocks.QUOTE_PAGE % symbol
    made = []

    def add(definition, value, unit, as_of, note=''):
        if value is not None:
            made.append({'entity': entity, 'metric': 'share price', 'definition': definition, 'value': value,
                         'unit': unit, 'as_of': as_of, 'source': source, 'source_url': url, 'note': note})

    currency = info.get('currency') or ''
    if single_day:
        add('open', info['open'], currency, '%s %s' % (info['first_time'], zone), 'first trade in the bars')
        add('intraday_high', info['high'], currency, '%s %s' % (info['high_time'], zone), 'highest bar')
        add('intraday_low', info['low'], currency, '%s %s' % (info['low_time'], zone), 'lowest bar')
    for claim in made:
        claim['source'] = '%s (%s bars)' % (source, info.get('bars') or 'intraday')
    # the close and the change come from the daily bars, like data_pack's: the same claims, not twins
    daily = '%s (daily bars)' % source
    if change:
        day = change['date'].isoformat()
        rows = [('close' if change['final'] else 'close_so_far', change['close'], currency, day,
                 'official close' if change['final'] else 'the market is still open')]
        if change['previous_close'] is not None:
            rows += [('previous_close', change['previous_close'], currency, change['previous_date'].isoformat(), ''),
                     ('day_change', round(change['change'], 4), currency, day, ''),
                     ('day_change_pct', change['change_pct'], '%', day, '')]
        for definition, value, unit, as_of, note in rows:
            made.append({'entity': entity, 'metric': 'share price', 'definition': definition, 'value': value,
                         'unit': unit, 'as_of': as_of, 'source': daily, 'source_url': url, 'note': note})
    return made
