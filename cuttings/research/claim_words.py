"""What a figure means (price, change, share...) and the period it covers."""

import re

from cuttings.research import claim_numbers


DEFINITIONS = {
    'close': 'official closing price of the day (closing auction included)',
    'close_so_far': 'last price while the market is still open (not a close)',
    'open': 'first trade of the day',
    'intraday_high': 'highest trade during the day',
    'intraday_low': 'lowest trade during the day',
    'previous_close': 'close of the previous trading day',
    'day_change': 'close minus the previous close',
    'day_change_pct': 'close against the previous close, in percent',
    'market_value': 'market capitalisation (shares outstanding x price)',
    'largest_fall_since': 'last day with a larger one-day fall (percent, adjusted closes)',
    'largest_rise_since': 'last day with a larger one-day rise (percent, adjusted closes)',
    'lowest_close_since': 'last day with a lower close (adjusted closes)',
    'highest_close_since': 'last day with a higher close (adjusted closes)',
    'rank_fall': 'rank of the day\'s fall among all days in the data',
    'rank_rise': 'rank of the day\'s rise among all days in the data',
    'high_52w': 'highest close of the 52 weeks before (adjusted)',
    'low_52w': 'lowest close of the 52 weeks before (adjusted)',
    'ytd_change_pct': 'change since the last close of the previous year, in percent (adjusted)',
    'value': 'a figure as reported by its source',
}
# words near a number that say what it is (English, French, Arabic). Ambiguous words ("fell to") allow
# several meanings.
WORDING = [
    ({'close'}, r'clos(?:e|ed|es|ing)\b|ended (?:the day )?at|finish(?:ed)? at|settled at|cl[oô]tur|ferm[ée]|'
                r'أغلق|إغلاق|اغلاق|اغلق'),
    ({'intraday_low'}, r'\blows?\b|lowest|as low as|bottomed|dipped (?:to|as low as)|touched|plus bas|أدنى|ادنى'),
    ({'intraday_high'}, r'\bhighs?\b|highest|as high as|peaked|plus haut|أعلى|اعلى'),
    ({'open'}, r'\bopen(?:ed|ing)?\b|ouvert|افتتاح|افتتح'),
    ({'previous_close'}, r'previous close|prior close|la veille|الإغلاق السابق'),
    ({'market_value'}, r'market (?:value|cap)|valued at|valuation|capitalisation|capitalization|القيمة السوقية'),
    ({'close', 'intraday_low', 'close_so_far'}, r'\b(?:fell|dropped|sank|slid|down) to\b|tomb[ée] [àa]\b|'
                                                r'هبط إلى|انخفض إلى|تراجع إلى'),
    # not a bare "up to": "a fund of up to €50 billion" is a limit, not a price that rose
    ({'close', 'intraday_high', 'close_so_far'}, r'\b(?:rose|climbed|jumped|went up|moved up) to\b|mont[ée] [àa]\b|'
                                                 r'ارتفع إلى|صعد إلى'),
]
CHANGE_WORDS = r'fell|fall|drop|dropp|plung|sank|slid|lost|down|tumbl|crash|rose|rise|jump|surg|gain|climb|soar|' \
               r'up\b|baiss|chut|hauss|انخفض|هبط|تراجع|ارتفع|قفز|خسر'
PRICE_WORDS = r'\bshares?\b|\bstock\b|clos(?:e|ed|ing)|\bopen(?:ed)?\b|سهم|أسهم|إغلاق|أغلق|action|cours'
FALL_WORDS = r'fell|fall|drop|dropp|plung|sank|slid|lost|down|tumbl|crash|baiss|chut|انخفض|هبط|تراجع|خسر'
ARABIC_DIGITS = str.maketrans('٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹', '01234567890123456789')
NUMBER = re.compile(
    r'(?:(?<![\w$€£])(?P<sign>[-−–]))?(?P<cur>US\$|\$|€|£)?\s?(?P<num>\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)'
    r'(?:\s?(?P<scale>trillions?|billions?|millions?|milliards?|bn|mn|tn|[tbmk]|مليارات|مليار|ملايين|مليون|تريليون)\b)?'
    r'(?:\s?(?P<pct>%|٪|percent\b|per cent\b|pour cent\b|في المئة|بالمئة))?'
    r'(?:\s?(?P<cur2>dollars?|euros?|دولار|يورو)\b)?', re.I)
SCALES = {'t': 1e12, 'b': 1e9, 'm': 1e6, 'k': 1e3, 'trillion': 1e12, 'tn': 1e12, 'تريليون': 1e12, 'billion': 1e9, 'bn': 1e9, 'مليار': 1e9,
          'million': 1e6, 'mn': 1e6, 'مليون': 1e6,
          'trillions': 1e12, 'billions': 1e9, 'milliard': 1e9, 'milliards': 1e9, 'مليارات': 1e9, 'millions': 1e6, 'ملايين': 1e6}
# meanings that are a price of one share: never a figure in millions or more ("€50 billion" is not a close)
PRICE_DEFINITIONS = {'close', 'close_so_far', 'open', 'intraday_high', 'intraday_low', 'previous_close'}
CHANGE_DEFINITIONS = {'day_change', 'day_change_pct', 'ytd_change_pct'}
ANY_CHANGE = 'a change'   # what "fell 19%" / "up 3%" means: any change claim, whatever its definition is called
# a definition whose name says it is a change: yoy_change_pct, revenue_growth, qoq_decline...
CHANGE_NAME = r'change|growth|grew|declin|increas|decreas|fall|drop|rise|gain|yoy|qoq|\bmom\b|_mom\b|delta'
# the period a change is measured over, said in the line or in the claim
PERIODS = [
    ('year on year', r'year[- ]on[- ]year|year[- ]over[- ]year|\byoy\b|\by/y\b|(?:from|than|on) a year (?:earlier|ago|before)|'
                     r'on the year|over (?:a|the) year|in a year\b|annual(?:ly)?\b|(?:sur|en) un an|glissement annuel|'
                     r'على أساس سنوي|مقارنة بالعام الماضي'),
    ('quarter on quarter', r'quarter[- ]on[- ]quarter|quarter[- ]over[- ]quarter|\bqoq\b|\bq/q\b|(?:from|than) the (?:previous|last|prior) '
                           r'quarter|sur un trimestre|على أساس فصلي|على أساس ربعي'),
    ('month on month', r'month[- ]on[- ]month|month[- ]over[- ]month|\bm/m\b|(?:from|than) the (?:previous|last|prior) month|'
                       r'sur un mois|على أساس شهري'),
    ('year to date', r'year[- ]to[- ]date|\bytd\b|this year so far|so far this year|since (?:the start of the year|january)|'
                     r'depuis le d[ée]but de l.ann[ée]e|منذ بداية العام'),
    ('the day', r'\btoday\b|on the day|in (?:a|one) day|in a single (?:day|session)|\bsession\b|(?:en|sur) une s[ée]ance|'
                r'في يوم واحد|خلال الجلسة'),
]
DEFINITION_PERIODS = {'day_change': 'the day', 'day_change_pct': 'the day', 'ytd_change_pct': 'year to date'}


def change_definition(definition):
    """The definition is a change (a sign belongs to it): the known ones, or one whose name says so
    (yoy_change_pct, revenue_growth...)."""
    name = str(definition or '').lower()
    return name in CHANGE_DEFINITIONS or bool(re.search(CHANGE_NAME, name))


def periods(text):
    """The periods a text names ({'year on year'}...)."""
    text = claim_numbers.normalise(text or '').replace('_', ' ')
    return {name for name, pattern in PERIODS if re.search(pattern, text, re.I)}


def claim_period(claim):
    """The period of a change claim: its definition's, else the one its name, metric or note says, or None."""
    known = DEFINITION_PERIODS.get(claim.get('definition'))
    if known:
        return known
    found = periods('%s %s %s' % (claim.get('definition') or '', claim.get('metric') or '', claim.get('note') or ''))
    return sorted(found)[0] if len(found) == 1 else None
