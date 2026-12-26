"""Figures for cross_check: the sentences of an article that are about a claim, the numbers in them
(amounts with their currency and scale, percentages), and which sources give the same number."""

import re

STOPWORDS = set('''a an the of in on at to for from by with and or as is was were be been are its it this that
these those how much many what which who whom when where why did does do has have had over about into than
le la les de des du un une et en au aux el los las del y que'''.split())

SCALE = {'trillion': 1e12, 'tn': 1e12, 't': 1e12, 'billion': 1e9, 'bn': 1e9, 'b': 1e9, 'million': 1e6,
         'mn': 1e6, 'm': 1e6, 'thousand': 1e3, 'k': 1e3}
CURRENCY = {'$': 'USD', 'us$': 'USD', 'usd': 'USD', '€': 'EUR', 'eur': 'EUR', '£': 'GBP', 'gbp': 'GBP',
            '¥': 'JPY', 'dollars': 'USD', 'euros': 'EUR', 'pounds': 'GBP'}
FIGURE = re.compile(
    r'(?P<cur>US\$|\$|€|£|¥|USD|EUR|GBP)?\s?(?P<num>\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)'
    r'(?:\s?(?P<scale>trillion|billion|million|thousand|tn|bn|mn|[tbmk])\b)?'
    r'(?:\s?(?P<pct>%|percent\b|per cent\b))?(?:\s(?P<cur2>dollars|euros|pounds)\b)?', re.I)


def keywords(claim):
    """The words that say what the claim is about (no numbers, no small words)."""
    words = re.findall(r'[^\W\d_]{2,}', (claim or '').lower(), re.UNICODE)
    return [w for w in words if w not in STOPWORDS]


def sentences(text):
    return [s.strip() for s in re.split(r'(?<=[.!?])\s+(?=[A-Z0-9"“‘(])|\n+', text or '') if s.strip()]


def figures(sentence):
    """[(kind, value, as written)]: kind 'USD'/'EUR'/... for amounts, '%' for percentages, '' for plain
    numbers with a scale. Years and small plain numbers are left out."""
    found = []
    for match in FIGURE.finditer(sentence):
        number = float(match.group('num').replace(',', ''))
        scale = (match.group('scale') or '').lower()
        currency = CURRENCY.get((match.group('cur') or match.group('cur2') or '').lower(), '')
        if match.group('pct'):
            found.append(('%', number, match.group(0).strip()))
        elif currency or scale:
            if scale in ('t', 'b', 'm', 'k') and not currency:
                continue  # "5 m" without a currency is too often a distance or a name
            found.append((currency, number * SCALE.get(scale, 1), match.group(0).strip()))
    return found


def relevant(sentence, words, need=None):
    """True when the sentence mentions enough of the claim's words (half of them, at least one)."""
    if not words:
        return True
    text = sentence.lower()
    hits = sum(1 for w in words if re.search(r'\b%s' % re.escape(w), text))
    return hits >= (need or max(1, (len(words) + 1) // 2))


def evidence(text, claim, limit=4):
    """[(sentence, figures)] of an article's sentences about the claim that give a figure."""
    words = keywords(claim)
    found = []
    for sentence in sentences(text):
        if len(sentence) > 600 or not relevant(sentence, words):
            continue
        numbers = figures(sentence)
        if numbers:
            found.append((sentence, numbers))
        if len(found) == limit:
            break
    return found


def group(observations, tolerance=0.02):
    """observations: [(source, kind, value, written, sentence, url)]. Groups the same figure (same kind,
    within tolerance, so $93.5B and $93.5 billion and 93,500 million agree). Most sources first."""
    groups = []
    for item in sorted(observations, key=lambda o: (o[1], o[2])):
        kind, value = item[1], item[2]
        for g in groups:
            if g['kind'] == kind and abs(g['value'] - value) <= tolerance * max(abs(g['value']), abs(value), 1e-9):
                g['items'].append(item)
                break
        else:
            groups.append({'kind': kind, 'value': value, 'items': [item]})
    for g in groups:
        g['sources'] = sorted(set(i[0] for i in g['items']))
    return sorted(groups, key=lambda g: (-len(g['sources']), g['kind'], -g['value']))


def money(kind, value):
    if kind == '%':
        return '%g%%' % value
    for scale, word in ((1e12, 'trillion'), (1e9, 'billion'), (1e6, 'million')):
        if abs(value) >= scale:
            number = ('%.2f' % (value / scale)).rstrip('0').rstrip('.')
            return '%s%s %s' % ({'USD': '$', 'EUR': '€', 'GBP': '£'}.get(kind, kind + ' ' if kind else ''), number, word)
    return '%s%g' % ({'USD': '$', 'EUR': '€', 'GBP': '£'}.get(kind, kind + ' ' if kind else ''), value)


# Capitalised words that are not what a figure is about (days, months, places of trading, roles).
NEUTRAL = set('''the a an in on at its it this that these those his her their our shares share stock stocks us u.s uk
ipo ceo cfo chief new york nasdaq nyse wall street monday tuesday wednesday thursday friday saturday sunday january
february march april may june july august september october november december jan feb mar apr jun jul aug sep sept
oct nov dec but and as after before while when since by for from with according reuters bloomberg however also
mr ms dr president inc corp ltd co group billion million trillion raises raised raise class shares offering offer
public market markets listing listed debut valuation valued company firm founder founders investors investor
record biggest largest first day week year quarter today yesterday sources source report reports said says
initial price priced pricing deal round funding revenue sales profit loss earnings index exchange'''.split())


def subject_words(claim):
    """What the claim is about: its capitalised words ('Anthropic'), or its first word when none are."""
    capitals = [w.lower() for w in re.findall(r"\b([A-Z][\w&-]+)", claim or '') if w.lower() not in NEUTRAL]
    return capitals or keywords(claim)[:1]


def about(sentence, written, subject, claim):
    """The other name a figure seems to be about ('SpaceX' in "...surpassed SpaceX's $75B listing"), or
    None when it is about the claim's subject (or no other name stands before it)."""
    position = sentence.find(written)
    before = sentence[max(0, position - 40):max(0, position)]   # a name close before the figure
    generic = set(keywords(claim)) - set(subject)
    for name in reversed(re.findall(r"\b([A-Z][\w&.-]*[\w])(?:['’]s)?", before)):
        word = name.lower().rstrip('.')
        if word in NEUTRAL or word in generic or re.match(r'^\d', word):
            continue
        if name.isupper() and len(name) <= 5:
            continue  # tickers and acronyms (ANT, AI): they can be the subject's own
        return None if word in subject else name
    return None
