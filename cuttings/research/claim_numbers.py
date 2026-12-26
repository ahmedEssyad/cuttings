"""Numbers in text: digits in any script, scales, fractions in words, signs."""

import re

from cuttings.research import claim_words


# a share said in words: "about a third", "two thirds", "half"; French and Arabic too. value in percent
FRACTIONS = [
    (r'two[- ]thirds|deux tiers|ثلثا|ثلثي', 200 / 3.0), (r'three[- ]quarters|trois quarts|ثلاثة أرباع', 75.0),
    (r'(?:a|one)[- ]third|un tiers|le tiers|ثلث', 100 / 3.0), (r'(?:a|one)[- ]quarter|un quart|le quart|ربع', 25.0),
    (r'(?:a|one)[- ]fifth|un cinqui[èe]me|خمس', 20.0), (r'(?:a|one)[- ]tenth|un dixi[èe]me|عشر', 10.0),
    (r'\bhalf\b|la moiti[ée]|moiti[ée]|نصف', 50.0),
]
APPROXIMATE = r'^(?:about|around|roughly|nearly|almost|some|more than|over|under|less than|close to|environ|près de|' \
              r'presque|plus d.|moins d.|حوالي|نحو|قرابة|أكثر من|أقل من)\s+'


def fraction(text):
    """(percent, approximate) for a share said in words ("about a third" -> (33.33, True)), or None."""
    text = (text or '').strip().lower()
    approximate = bool(re.match(APPROXIMATE, text))
    rest = re.sub(APPROXIMATE, '', text)
    for pattern, value in FRACTIONS:
        if re.fullmatch(r'(?:%s)(?: of\b.*| des?\b.*)?' % pattern, rest):
            return round(value, 4), approximate
    return None


def parse_value(text):
    """(value, unit, written) from what a person types as a claim's value: "€50 billion" -> (5e10, 'EUR'),
    "2030" -> (2030, ''), "33%" -> (33, '%'), "about a third" -> (33.33, '%'). None when it is no figure."""
    written = str(text).strip()
    plain = normalise(written).replace(',', '')
    if re.fullmatch(r'[-−]?\d+(?:\.\d+)?', plain):
        return float(plain.replace('−', '-')), '', written
    found = numbers(written)
    if len(found) == 1:
        return found[0]['value'], found[0]['unit'], written
    share = fraction(written)
    if share:
        return share[0], '%', written
    return None


def normalise(text):
    """Arabic-Indic digits and separators as ASCII ('٦٤٫٦٧' -> '64.67')."""
    return (text or '').translate(claim_words.ARABIC_DIGITS).replace('٫', '.').replace('٬', ',')


def numbers(text):
    """[{'value', 'unit' ('USD', 'EUR', 'GBP', '%' or ''), 'decimals', 'written', 'start'}] in a line. Years and
    small counts without a unit are left out."""
    text = normalise(text)
    found = []
    for match in claim_words.NUMBER.finditer(text):
        raw = match.group('num')
        value = float(raw.replace(',', ''))
        currency = (match.group('cur') or match.group('cur2') or '').lower()
        unit = '%' if match.group('pct') else '×' if re.match(r'\s?(?:×|x(?![a-zA-Z]))', text[match.end():match.end() + 2]) and \
            not match.group('cur') else {'$': 'USD', 'us$': 'USD', 'dollar': 'USD', 'dollars': 'USD',
                                                'دولار': 'USD', '€': 'EUR', 'euro': 'EUR', 'euros': 'EUR',
                                                'يورو': 'EUR', '£': 'GBP'}.get(currency, '')
        scale_word = (match.group('scale') or '').lower()
        if scale_word in ('t', 'b', 'm', 'k') and not currency:
            scale_word = ''  # "5 m" without a currency is often a distance
        scale = claim_words.SCALES.get(scale_word, 1)
        if not unit and scale == 1 and ('.' not in raw or re.match(r'^(19|20)\d{2}$', raw)):
            continue  # "2026", "50 years", "4 chips": not a figure to check
        decimals = len(raw.split('.')[1]) if '.' in raw else 0
        if match.group('sign'):
            value = -value
        found.append({'value': value * scale, 'unit': unit, 'decimals': decimals, 'scale': scale,
                      'written': match.group(0).strip(), 'start': match.start(), 'end': match.end()})
    return found


LEFT_OUT = re.compile(r'(?<![\w.,/:-])\d+(?:[.,:/–-]\d+)*(?:s|st|nd|rd|th|e|er|[eè]me)?(?![\w-])', re.I)


def left_out(text, names=()):
    """The numbers in digits that numbers() leaves out, as written: dates, counts, scores, ranks ("1968", "15",
    "4-0", "15th", "1980s"). Digits inside a name or a model ("i7", "Q3", "4K", "F-16") are not numbers, nor is
    a model's number right after one of names ("Intel 4004"), unless it can be a year."""
    text = normalise(text)
    known = [(n['start'], n['end']) for n in numbers(text)]
    out = []
    for match in LEFT_OUT.finditer(text):
        before = text[:match.start()].rstrip().lower()
        model = re.fullmatch(r'\d{3,}', match.group(0)) and not re.fullmatch(r'(?:1[5-9]|20)\d\d', match.group(0)) and \
            any(n and re.search(r'(?<!\w)%s$' % re.escape(n.lower()), before) for n in names)
        if not model and not any(start <= match.start() < end for start, end in known):
            out.append(match.group(0))
    return list(dict.fromkeys(out))


def wording(text, number, previous_end=0):
    """The meanings the words just before a number allow (set), or None when they say nothing."""
    text = normalise(text)
    before = text[max(previous_end, number['start'] - 45):number['start']]
    closest = None  # the meaning word nearest the number wins: "fell to a low of $64.67" is the low
    for allowed, pattern in claim_words.WORDING:
        for match in re.finditer(pattern, before, re.I):
            if closest is None or match.end() > closest[0]:
                closest = (match.end(), allowed)
    if closest:
        allowed = set(closest[1])
        if (number.get('scale') or 1) >= 1e6 or abs(number['value']) >= 1e6:
            allowed -= claim_words.PRICE_DEFINITIONS  # billions are not the price of a share
        return allowed or None
    if number['unit'] == '%' and re.search(claim_words.CHANGE_WORDS, before + text[number['end']:number['end'] + 25], re.I):
        return {'day_change_pct', 'ytd_change_pct', 'value', claim_words.ANY_CHANGE}
    return None


RISE_WORDS = r'\bup\b|\brose|\brise|\bgain|\bgrew|\bgrowth|\bjump|\bclimb|\bsoar|\bhausse|ارتفع|نمو|صعد'


def signed(text, number, previous_end=0):
    """The number with the sign its words give it: the change word nearest before it ("down 12%", "up 21%"),
    else the first right after it ("a 5% drop"). A minus written in the number already counts."""
    value = number['value']
    if value <= 0 or number['unit'] != '%':
        return value
    text = normalise(text)
    before = text[max(previous_end, number['start'] - 30):number['start']]
    nearest = None
    for kind, pattern in (('fall', claim_words.FALL_WORDS), ('rise', RISE_WORDS)):
        for match in re.finditer(pattern, before, re.I):
            if nearest is None or match.end() > nearest[0]:
                nearest = (match.end(), kind)
    if nearest is None:
        after = text[number['end']:number['end'] + 15]
        firsts = [(m.start(), kind) for kind, pattern in (('fall', claim_words.FALL_WORDS), ('rise', RISE_WORDS))
                  for m in [re.search(pattern, after, re.I)] if m]
        nearest = min(firsts) if firsts else None
    return -value if nearest and nearest[1] == 'fall' else value


def same_value(number, claim):
    """The line's number is the claim's value as written (rounded to the line's decimals)."""
    if number['unit'] and claim.get('unit') and number['unit'] != claim['unit']:
        return False
    value = claim.get('value')
    if claim.get('unit') == 'date' or not isinstance(value, (int, float)):
        return False                    # a date or words: no figure of the line can be it
    scale = number.get('scale') or 1
    shown = round(value / scale, number['decimals']) * scale
    if number['unit'] == '%':
        return abs(abs(shown) - number['value']) < 1e-9 * max(1, number['value'])
    return abs(shown - number['value']) < 1e-9 * max(1, number['value'])
