"""Typed claims and checking a line of a script against them."""

import re

from cuttings.research import claim_numbers, claim_spans, claim_words


def check_text(text, claims, entity_names=(), used=None):
    """[(severity, message)] for the numbers in a script line. severity: 'ok', 'wrong' (the number means
    something else than the line says), 'unsourced' (no claim gives it), 'other' (the line's wording has a
    claim with another value). entity_names: what the line is about when it does not say (the script's
    subject): their claims come first. used: a list that gets the claims behind the 'ok' answers."""
    results, previous_end = claim_spans.check_spans(text, claims, used), 0
    text_n = claim_numbers.normalise(text)
    about = claim_numbers.normalise(' '.join([text] + [n for n in entity_names if n]))  # the line with its subject
    for number in claim_numbers.numbers(text):
        meanings = claim_numbers.wording(text_n, number, previous_end)
        previous_end = number['end']
        matching = [c for c in claims if claim_numbers.same_value(number, c)]
        if number['unit'] == '%' and matching:
            falls = re.search(claim_words.FALL_WORDS, text_n[max(0, number['start'] - 45):number['end'] + 25], re.I)
            signed = [c for c in matching if c.get('value') is None or (float(c['value']) < 0) == bool(falls)
                      or float(c['value']) == 0]
            matching = signed or matching
        said_periods = claim_words.periods(text_n)
        fitting = sorted((c for c in matching if meanings is None or claim_meanings(c) is None
                          or meanings & claim_meanings(c)),
                         key=lambda c: (-is_about(c, entity_names), -(claim_words.claim_period(c) in said_periods),
                                        -overlap(about, c)))
        matching = sorted(matching, key=lambda c: (-is_about(c, entity_names), -overlap(about, c)))
        if fitting:
            claim = fitting[0]
            period = claim_words.claim_period(claim) if claim_words.change_definition(claim.get('definition')) else None
            if said_periods and period and period not in said_periods:
                results.append(('other', '%s: the line says %s, but the claim with this value (%s, %s) is a change over '
                                         '%s' % (number['written'], ' / '.join(sorted(said_periods)), claim['definition'],
                                                 claim.get('entity') or '', period)))
                continue
            if used is not None:
                used.append(claim)
            results.append(('ok', '%s = %s (%s%s, as of %s, %s)' % (
                number['written'], claim['definition'], claim.get('entity') or '',
                ', ' + claim['metric'] if claim.get('metric') and claim['metric'] not in ('value', 'share price') else '',
                claim.get('as_of') or '?', claim.get('source') or '?')))
            continue
        if matching:
            claim = matching[0]
            said = ('a change (any change definition: day_change_pct, yoy_change_pct, ..._growth)' if claim_words.ANY_CHANGE in meanings
                    else ' or '.join(sorted(meanings)))
            right = [c for c in claims if c.get('definition') in meanings and c.get('entity') == claim.get('entity')
                     and str(c.get('as_of', ''))[:10] == str(claim.get('as_of', ''))[:10]
                     and (c.get('unit') or '') == (number['unit'] or c.get('unit') or '')]   # a percent is not "$114 billion"
            hint = ' The %s that day is %s.' % (right[0]['definition'], show(right[0])) if right else ''
            results.append(('wrong', '%s: the line says %s, but %s is the %s (%s, as of %s).%s' % (
                number['written'], said, number['written'], claim['definition'], claim_words.DEFINITIONS.get(claim['definition'], ''),
                claim.get('as_of') or '?', hint)))
            continue
        if meanings and 'value' in meanings and re.search(claim_words.PRICE_WORDS, text_n, re.I):
            # "down 26%" in a line about the share price: the day's change claim is the one to compare
            right = about_line([c for c in claims if c.get('definition') == 'day_change_pct'], about)
            if right:
                results.append(('other', '%s: no claim has this value; the day change claim%s: %s' % (
                    number['written'], 's are' if len(right) > 1 else ' is',
                    '; '.join('%s %s (as of %s)' % (c.get('entity') or '', show(c), c.get('as_of')) for c in right[:3]))))
                continue
        if meanings and 'value' not in meanings:  # a precise wording ("closed at"), not just "up 21%"
            right = about_line([c for c in claims if c.get('definition') in meanings], about)
            if right:
                results.append(('other', '%s: no claim has this value; the %s claim%s: %s' % (
                    number['written'], '/'.join(sorted(meanings)), 's are' if len(right) > 1 else ' is',
                    '; '.join('%s %s (as of %s)' % (c.get('entity') or '', show(c), c.get('as_of')) for c in right[:3]))))
                continue
        results.append(('unsourced', '%s: no typed claim gives this number - add it with its source (claims '
                                     'action="add") or check it' % number['written']))
    folded = text_n.lower()
    for claim in claims:  # a figure said in words ("about a third"): the claim's own wording in the line
        written = str(claim.get('written') or '').lower()
        if written and not re.search(r'\d', written):
            core = re.sub(claim_numbers.APPROXIMATE, '', written).strip()
            if core and re.search(r'(?<!\w)%s(?!\w)' % re.escape(core), folded):
                if used is not None:
                    used.append(claim)
                results.append(('ok', '"%s" = %s (%s, as of %s, %s)' % (core, claim.get('what') or claim['definition'],
                                                                     claim.get('entity') or '', claim.get('as_of') or '?',
                                                                     claim.get('source') or '?')))
    return results


def is_about(claim, names):
    """1 when the claim's entity is one of names (or contains it: "Intel (INTC)" for "Intel"), else 0."""
    entity = (claim.get('entity') or '').lower()
    return int(bool(entity) and any(n and (n.lower() == entity or re.search(r'\b%s\b' % re.escape(n.lower()), entity))
                                    for n in names))


def claim_meanings(claim):
    """What a claim's number means: its definition; for a figure 'as reported' ('value', e.g. from the notes)
    the meaning its own words give ("close 65.76" is a close), or None (any meaning)."""
    definition = claim.get('definition')
    if definition != 'value':
        return {definition, claim_words.ANY_CHANGE} if claim_words.change_definition(definition) else {definition}
    words = claim_numbers.normalise(claim.get('what') or '')
    for allowed, pattern in claim_words.WORDING:
        if words and re.search(pattern, words, re.I):
            return set(allowed) | {'value'}
    return None


def _overlap_words(text):
    """Words of 4+ letters, plus the short ones that tell figures apart: US, EU, UK, Q3, H1, a year."""
    text = claim_numbers.normalise(text or '')
    words = set(w.lower() for w in re.findall(r'\w{4,}', text))
    words |= set(w.lower() for w in re.findall(r'\b(?:[A-Z]{2,3}|[QH][1-4]|[1-4]Q)\b', text))
    words |= set(re.findall(r'\b(?:19|20)\d{2}\b', text))
    return words


def overlap(text, claim):
    """How many words a line shares with a claim's entity, metric, note and date (short ones that tell two
    figures apart count: "US", "Q3", "2025")."""
    return len(_overlap_words(text) & _overlap_words('%s %s %s %s %s' % (
        claim.get('entity') or '', claim.get('metric') or '', claim.get('note') or '', claim.get('what') or '',
        claim.get('as_of') or '')))


def about_line(found, text):
    """The claims about what the line names (a word of the claim's entity in the line) when there are such,
    else all of them."""
    words = set(re.findall(r'\w+', text.lower()))
    named = [c for c in found if words & set(w for w in re.findall(r'\w+', (c.get('entity') or '').lower()) if len(w) > 2)]
    return named or found


def data_start(claim):
    """Where the data behind a computed claim starts: its data_start, or read from its source ("computed from
    daily adjusted closes 1980-03-17 to ...") for claims saved before data_start was kept."""
    if claim.get('data_start'):
        return str(claim['data_start'])
    found = re.search(r'from daily adjusted closes (\d{4}-\d{2}-\d{2}) to', str(claim.get('source') or ''))
    return found.group(1) if found else None


def is_change(claim):
    """A percent that is a change (shown with its sign: +21.00%), not a share (33%)."""
    try:
        negative = float(claim.get('value')) < 0   # a share is never below zero
    except (TypeError, ValueError):
        negative = False
    return claim_words.change_definition(claim.get('definition')) or bool(claim.get('change')) or negative


def show(claim, written=True):
    """The claim's value as a person reads it: its written form when it has one ("€50 billion", "about a
    third"), else formatted from the value."""
    if written and claim.get('written'):
        return str(claim['written'])
    unit = claim.get('unit') or ''
    start = data_start(claim)
    if unit == 'date' and start and str(claim.get('value')) == start and str(claim.get('definition', '')).endswith('_since'):
        return 'none since the data starts on %s' % start   # not a real date of a larger move
    if unit == 'date' or not isinstance(claim.get('value'), (int, float)):
        return str(claim.get('value'))
    value = float(claim['value'])
    if unit == '%':
        return '%+.2f%%' % value if is_change(claim) else ('%.2f' % value).rstrip('0').rstrip('.') + '%'
    if unit in ('USD', 'EUR', 'GBP'):
        symbol = {'USD': '$', 'EUR': '€', 'GBP': '£'}[unit]
        for scale, word in ((1e12, ' trillion'), (1e9, ' billion'), (1e6, ' million')):
            if abs(value) >= scale:
                return '%s%.2f%s' % (symbol, value / scale, word)
        return '%s%.2f' % (symbol, value)
    if unit == 'date':
        return str(claim['value'])
    return ('%.4f' % value).rstrip('0').rstrip('.') + (' ' + unit if unit else '')


def same_claim(a, b):
    """The same fact (a newer copy replaces it): same entity, meaning, date and source - and, for figures
    'as reported', the same metric and note (two figures of one report are two claims)."""
    keys = ('entity', 'definition', 'as_of', 'source') + (('metric', 'note') if a.get('definition') == 'value' else ())
    return all(str(a.get(k) or '') == str(b.get(k) or '') for k in keys)
