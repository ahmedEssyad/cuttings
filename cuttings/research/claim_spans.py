"""Spans of time in a line ("since 1974", "in 50 years") checked against claims."""

import datetime
import re

from cuttings.research import claim_checks, claim_numbers, claim_words


NUMBER_WORDS = {'two': 2, 'three': 3, 'four': 4, 'five': 5, 'six': 6, 'seven': 7, 'eight': 8, 'nine': 9, 'ten': 10,
                'twenty': 20, 'thirty': 30, 'forty': 40, 'fifty': 50, 'sixty': 60, 'seventy': 70, 'eighty': 80,
                'ninety': 90, 'hundred': 100, 'deux': 2, 'trois': 3, 'quatre': 4, 'cinq': 5, 'dix': 10, 'vingt': 20,
                'trente': 30, 'quarante': 40, 'cinquante': 50, 'cent': 100, 'عشر': 10, 'عشرين': 20, 'ثلاثين': 30,
                'أربعين': 40, 'خمسين': 50, 'ستين': 60, 'سبعين': 70, 'ثمانين': 80, 'تسعين': 90, 'مئة': 100, 'مائة': 100,
                'خمسة': 5, 'خمس': 5, 'ثلاثة': 3, 'أربعة': 4, 'ستة': 6, 'سبعة': 7}
SPANS = [  # (pattern, kind): kind 'year' gives the year itself, 'years'/'decades' a length back from the claim's date
    (r'\bsince (?:at least )?(\d{4})\b|\bdepuis (\d{4})\b|منذ (?:عام )?(\d{4})', 'year'),
    (r'\b(?:in|over|for) (?:(?:more than|almost|nearly|over|about) )?(\d+|[a-z]+) years?\b|'
     r'\ben (?:plus de )?(\d+|[a-z]+) ans\b|(?:منذ|في) (?:أكثر من |نحو )?(\d+|\S+) (?:عاما|عامًا|سنة|سنوات|أعوام)', 'years'),
    (r'\b(?:in|over|for) (?:(?:more than|almost|nearly|over|about) )?(\d+|[a-z]+) decades?\b|'
     r'\ben (?:plus de )?(\d+|[a-z]+) d[ée]cennies\b|(?:منذ|في) (?:أكثر من )?(\d+|\S+) عقود?', 'decades'),
]


def spans(text):
    """[(year or None, years back or None, written)]: "since 1974" -> (1974, None), "in 50 years" -> (None, 50)."""
    text = claim_numbers.normalise(text)
    found = []
    for pattern, kind in SPANS:
        for match in re.finditer(pattern, text, re.I):
            raw = next(g for g in match.groups() if g)
            value = int(raw) if raw.isdigit() else NUMBER_WORDS.get(raw.lower())
            if value is None:
                continue
            if kind == 'year':
                found.append((value, None, match.group(0)))
            else:
                found.append((None, value * (10 if kind == 'decades' else 1), match.group(0)))
    return found


def check_spans(text, claims, used=None):
    """[(severity, message)] for "since 1974" / "in 50 years" in a line. Supported by a claim whose note or date
    names a year at or before the one the line reaches (a source that goes back that far); else checked
    against the computed comparisons (definitions ending in _since), which know where their data starts.
    used: a list that gets the claims behind the 'ok' answers."""
    results = []
    text_n = claim_numbers.normalise(text)
    falls = bool(re.search(claim_words.FALL_WORDS + r'|worst|lowest|pire|أسوأ', text_n, re.I))
    computed = [c for c in claims if str(c.get('definition', '')).endswith('_since')]
    preferred = [c for c in computed if ('fall' in c['definition'] or 'lowest' in c['definition']) == falls]
    computed = claim_checks.about_line(preferred or computed, text_n)
    dated = [int(str(c.get('as_of'))[:4]) for c in computed if re.match(r'\d{4}', str(c.get('as_of')))]
    for year, back, written in spans(text):
        wanted = year if year is not None else (dated[0] - back if dated else datetime.date.today().year - back)
        support = None
        for claim in claims:
            if claim in computed:
                continue
            years = [int(y) for y in re.findall(r'\b(1[5-9]\d{2}|20\d{2})\b', '%s %s' % (claim.get('note') or '', claim.get('as_of') or ''))]
            if any(wanted - 15 <= y <= wanted for y in years):
                support = claim
                break
        if support:
            if used is not None:
                used.append(support)
            results.append(('ok', '"%s" (back to %d): %s [%s]' % (written, wanted, (support.get('note') or '')[:140],
                                                                 support.get('source'))))
            continue
        verdict = None
        for claim in computed:
            start, last = claim_checks.data_start(claim) or '', str(claim.get('value') or '')
            if start and last == start and wanted < int(start[:4]):
                verdict = ('wrong', '"%s" reaches back to %d, but the data behind it (%s) starts on %s: it is only the '
                                    'largest since then and shows nothing about %d. Give a source that goes back that '
                                    'far (claims action="add"), or say "since %s".' % (written, wanted, claim.get('source'),
                                                                                    start, wanted, start[:4]))
            elif re.match(r'\d{4}', last) and last != start and int(last[:4]) > wanted:
                verdict = ('wrong', '"%s" (%d): %s - a larger move came later, on %s.' % (
                    written, wanted, claim.get('note') or claim['definition'], last))
            else:
                if used is not None:
                    used.append(claim)
                verdict = ('ok', '"%s": %s [%s]' % (written, claim.get('note') or claim['definition'], claim.get('source')))
            break
        results.append(verdict or ('unsourced', '"%s": nothing compares with %d - data_pack gives the comparison its data '
                                               'supports; further back needs a source (claims action="add")' % (written, wanted)))
    return results
