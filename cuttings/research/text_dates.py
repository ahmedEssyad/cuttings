"""When things happened, as an article's own text says it (English, French, Arabic): written dates, a day and month
whose year the publication date gives, a month and year, 'yesterday', 'on Tuesday', and years alone - each with
how precise it is and the words around it. Also the words the text quotes. No network: research/ helpers for
read_article and the timeline. An article's publication date says when it was written, not when its events were:
a 2016 statement re-published in 2024 looks like news unless the dates inside are read."""

import datetime
import re

ARABIC_DIGITS = str.maketrans('٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹', '01234567890123456789')

# month names -> number; Arabic in the Maghreb/Egyptian form and the Levantine one
MONTHS = {}
for number, names in enumerate([
        'january jan janvier janv يناير ينایر جانفي كانون_الثاني',
        'february feb février fevrier févr fevr فبراير فبرایر فيفري شباط',
        'march mar mars مارس آذار اذار',
        'april apr avril avr أبريل ابريل إبريل أفريل افريل نيسان',
        'may mai مايو ماي أيار ايار',
        'june jun juin يونيو يونيه جوان حزيران',
        'july jul juillet juil يوليو يوليه يوليوز جويلية تموز',
        'august aug août aout أغسطس اغسطس أغشت اغشت غشت أوت اوت آب',
        'september sep sept septembre سبتمبر شتنبر أيلول ايلول',
        'october oct octobre أكتوبر اكتوبر تشرين_الأول تشرين_الاول',
        'november nov novembre نوفمبر نونبر تشرين_الثاني',
        'december dec décembre decembre déc ديسمبر دجنبر كانون_الأول كانون_الاول'], 1):
    for name in names.split():
        MONTHS[name.replace('_', ' ')] = number
_NAMES = '|'.join(sorted((re.escape(m) for m in MONTHS), key=len, reverse=True))
# Arab papers write both month names: "25 حزيران/يونيو 2006", "آب/أغسطس" - the second one is passed over
MONTH = r'(%s)(?:\s*/\s*(?:%s))?' % (_NAMES, _NAMES)
# after a month name: a dot (Dec.), "de" (French/Spanish), Arabic "من"/"عام"/"سنة"
YEAR_GLUE = r'[.,]?\s+(?:de\s+|d\'|عام\s+|سنة\s+|من\s+(?:عام\s+|سنة\s+)?)?'
DAY = r'(\d{1,2})(?:er|e|st|nd|rd|th)?'

WEEKDAYS = {}
for number, names in enumerate(['monday lundi الاثنين الإثنين', 'tuesday mardi الثلاثاء', 'wednesday mercredi الأربعاء الاربعاء',
                                'thursday jeudi الخميس', 'friday vendredi الجمعة', 'saturday samedi السبت',
                                'sunday dimanche الأحد الاحد']):
    for name in names.split():
        WEEKDAYS[name] = number
RELATIVE = {'yesterday': -1, 'hier': -1, 'أمس': -1, 'امس': -1, 'البارحة': -1,
            'tomorrow': 1, 'demain': 1, 'غدا': 1, 'غداً': 1}
SHORT_ENGLISH = {'jan', 'feb', 'mar', 'apr', 'may', 'jun', 'jul', 'aug', 'sep', 'sept', 'oct', 'nov', 'dec'}
NEXT_WORDS = r'(?:next|coming|prochain|prochaine|المقبل|المقبلة|القادم|القادمة)'

# a number may follow an Arabic letter glued to it ("و3 آذار": and 3 March), a month name an Arabic preposition
NUMBER_START = r'(?<!\d)'
NAME_START = r'(?<![A-Za-zÀ-ÿ\d])'
PATTERNS = [   # (kind, regex); the most precise first: a span used once is not read again
    ('iso', NUMBER_START + r'(\d{4})-(\d{1,2})-(\d{1,2})(?!\d)'),
    ('numeric', NUMBER_START + r'(\d{1,2})[/.](\d{1,2})[/.](\d{4})(?!\d)'),
    ('day month year', NUMBER_START + DAY + r'\s+' + MONTH + YEAR_GLUE + r'(\d{4})(?!\d)'),
    ('month day year', NAME_START + MONTH + r'\.?\s+' + DAY + r',?\s+(\d{4})(?!\d)'),
    ('month year', NAME_START + MONTH + YEAR_GLUE + r'((?:19|20)\d{2})(?!\d)'),
    ('day month', NUMBER_START + DAY + r'\s+' + MONTH + r'(?!\w)'),
    ('month day', NAME_START + MONTH + r'\.?\s+' + DAY + r'(?!\d)'),
]
QUOTES = [r'“([^”]{20,900})”', r'«\s*([^»]{20,900}?)\s*»', r'„([^“”]{20,900})[“”]', r'"([^"\n]{20,900})"']


def _flags():
    return re.I | re.UNICODE


def _month(name):
    return MONTHS.get(name.lower().rstrip('.'))


def _day(year, month, day):
    try:
        return datetime.date(int(year), int(month), int(day))
    except (TypeError, ValueError):
        return None


def _near_year(month, day, published):
    """The date of a day and month written without a year: the one nearest the publication date (a December
    event in a January article is last year's)."""
    if not published:
        return None
    best = None
    for year in (published.year - 1, published.year, published.year + 1):
        candidate = _day(year, month, day)
        if candidate and (best is None or abs((candidate - published).days) < abs((best - published).days)):
            best = candidate
    return best


def _context(text, start, end, width=70):
    before = text[max(0, start - width):start]
    after = text[end:end + width]
    return re.sub(r'\s+', ' ', ('…' if start > width else '') + before + text[start:end] + after +
                  ('…' if end + width < len(text) else '')).strip()


def parse_day(value):
    """A date from '2026-12-10', '2026-12-10 14:02 UTC', '2026-12-10T...'; None for anything else."""
    found = re.match(r'(\d{4})-(\d{2})-(\d{2})', str(value or ''))
    return _day(*found.groups()) if found else None


def dates_in(text, published=None):
    """[{'said', 'date' (YYYY-MM-DD, YYYY-MM or YYYY), 'precision' (day, month, year), 'how', 'at', 'context'}]
    in the order of the text. published (a date): gives the year of '10 December' and the day of 'yesterday'
    and 'on Tuesday'. how: written, year from the publication date, from the publication date, order unsure
    (10/07/2026: day first, as in French and Arabic; a US page would mean 7 October)."""
    text = (text or '').translate(ARABIC_DIGITS)
    used, found = [], []

    def free(start, end):
        return all(end <= a or start >= b for a, b in used)

    def add(match, date, precision, how):
        if not free(match.start(), match.end()):
            return
        used.append((match.start(), match.end()))
        found.append({'said': match.group(0), 'date': date, 'precision': precision, 'how': how,
                      'at': match.start(), 'context': _context(text, match.start(), match.end())})

    for kind, pattern in PATTERNS:
        for match in re.finditer(pattern, text, _flags()):
            groups = match.groups()
            if re.search(r'\bMars\b', match.group(0)):
                continue        # the planet ("Mars 2020 rover"); the French month is written in lower case
            if kind == 'iso':
                day = _day(*groups)
                day and add(match, day.isoformat(), 'day', 'written')
            elif kind == 'numeric':
                first, second, year = int(groups[0]), int(groups[1]), groups[2]
                day = _day(year, second, first) if second <= 12 else _day(year, first, second)
                if day:
                    add(match, day.isoformat(), 'day', 'order unsure' if first <= 12 and second <= 12 and first != second
                        else 'written')
            elif kind == 'day month year':
                day = _day(groups[2], _month(groups[1]), groups[0])
                day and add(match, day.isoformat(), 'day', 'written')
            elif kind == 'month day year':
                day = _day(groups[2], _month(groups[0]), groups[1])
                day and add(match, day.isoformat(), 'day', 'written')
            elif kind == 'month year':
                add(match, '%s-%02d' % (groups[1], _month(groups[0])), 'month', 'written')
            else:                        # a day and a month: the year comes from the publication date
                day_text, month_text = (groups[0], groups[1]) if kind == 'day month' else (groups[1], groups[0])
                if len(month_text) < 3 or not 1 <= int(day_text) <= 31:
                    continue
                if re.fullmatch(r'[a-z]{3,4}\.?', month_text) and month_text.lower().rstrip('.') in SHORT_ENGLISH:
                    continue     # "section 3 may apply": a short English month in lower case is a word
                day = _near_year(_month(month_text), int(day_text), published)
                day and add(match, day.isoformat(), 'day', 'year from the publication date')
    if published:
        for match in re.finditer(r'(?<!\w)(%s)(?!\w)' % '|'.join(map(re.escape, RELATIVE)), text, _flags()):
            day = published + datetime.timedelta(days=RELATIVE[match.group(1).lower()])
            add(match, day.isoformat(), 'day', 'from the publication date')
        for match in re.finditer(r'(?<!\w)(?:(%s)\s+)?(?:on\s+|le\s+|يوم\s+)?(%s)(?:\s+(%s))?(?!\w)' % (
                NEXT_WORDS, '|'.join(map(re.escape, WEEKDAYS)), NEXT_WORDS), text, _flags()):
            if re.match(r'\s*\d', text[match.end():match.end() + 4]):
                continue        # "lundi 29 juillet", "samedi 22 juin 2019": the weekday belongs to the date after it
            weekday = WEEKDAYS[match.group(2).lower()]
            if match.group(1) or match.group(3):     # "next Monday", "الاثنين المقبل": the coming one
                day = published + datetime.timedelta(days=(weekday - published.weekday() - 1) % 7 + 1)
            else:                                    # "on Monday": the last one, the day itself included
                day = published - datetime.timedelta(days=(published.weekday() - weekday) % 7)
            add(match, day.isoformat(), 'day', 'from the publication date (weekday)')
    for match in re.finditer(r'(?<![\d/-])(?<!\d\.)((?:19|20)\d{2})(?![\d/-]|\.\d)', text):
        add(match, match.group(1), 'year', 'written')
    return sorted(found, key=lambda d: d['at'])


def quotes_in(text, limit=12):
    """[{'quote', 'before', 'after'}]: words the text puts in quotation marks (four words or more), with what
    stands just before and after them - where an article names who said them."""
    found, seen = [], set()
    for pattern in QUOTES:
        for match in re.finditer(pattern, text or ''):
            quote = re.sub(r'\s+', ' ', match.group(1)).strip()
            key = quote.lower()[:60]
            if len(quote.split()) < 4 or key in seen:
                continue
            seen.add(key)
            before = re.sub(r'\s+', ' ', text[max(0, match.start() - 90):match.start()]).strip()
            after = re.sub(r'\s+', ' ', text[match.end():match.end() + 70]).strip()
            found.append({'quote': quote, 'before': before, 'after': after, 'at': match.start()})
    return sorted(found, key=lambda q: q['at'])[:limit]


def old_story(found, published, days=365):
    """Why the dates in the text say the events are much older than the publication date (a story re-dated or
    re-published), or None. Only full dates and months count; one recent date is enough to clear it."""
    if not published:
        return None
    exact = [d for d in found if d['precision'] in ('day', 'month') and d['how'] == 'written']
    if len(exact) < 2 or any(int(d['date'][:4]) >= published.year for d in found if d['how'] == 'written'):
        return None     # a text naming its own year (an analysis looking back) is not an old story
    latest = max(parse_day(d['date'] if len(d['date']) == 10 else d['date'] + '-28') or published for d in exact)
    if (published - latest).days < days:
        return None
    return ('every date and year written in the text is %s or earlier, though the article is dated %s: a look back, '
            'or an old story re-published under a new date? Used as news of %d, find its first report first'
            % (latest.isoformat()[:7], published.isoformat(), published.year))


def lines(found, quotes, published=None, limit=15):
    """The reply's lines: the dates (in time order, each once with how often and its first context), the years
    named alone, the quoted words; a warning when the events are much older than the article."""
    out = []
    warning = old_story(found, published)
    if warning:
        out.append('CHECK THE DATE: ' + warning)
    later = sorted(set(d['date'] for d in found if d['how'] == 'written' and d['precision'] == 'day' and published
                       and (parse_day(d['date']) - published).days > 2))
    if later:
        out.append('Dates after the article\'s own date (%s): %s - plans or announced dates, or the text was updated '
                   'after it was dated; an event it reports may be later than %s' % (
                       published, ', '.join(later[:6]), published))
    precise = {}
    for item in found:
        if item['precision'] != 'year':
            precise.setdefault(item['date'], []).append(item)
    if precise:
        out.append('Dates in the text (when things happened, as the text says - not when it was written):')
        for date in sorted(precise)[:limit]:
            items = precise[date]
            how = '' if items[0]['how'] == 'written' else ' [%s]' % items[0]['how']
            out.append('- %s%s%s: %s' % (date, ' (x%d)' % len(items) if len(items) > 1 else '', how,
                                         items[0]['context'][:170]))
        if len(precise) > limit:
            out.append('- ... and %d more dates' % (len(precise) - limit))
    years = {}
    for item in found:
        if item['precision'] == 'year':
            years[item['date']] = years.get(item['date'], 0) + 1
    if years:
        out.append('Years named alone: %s' % ', '.join('%s%s' % (y, ' (x%d)' % n if n > 1 else '')
                                                      for y, n in sorted(years.items())))
    if quotes:
        out.append('Quoted words (who said them is in the words around; check before quoting):')
        for item in quotes:
            out.append('- …%s «%s» %s…' % (item['before'][-60:], item['quote'][:220], item['after'][:50]))
    return out


def bound(value, end=False):
    """The first day ('2018' -> 2018-01-01, '2018-07' -> 2018-07-01) or, with end, the last day of a year, a month
    or a day written YYYY, YYYY-MM or YYYY-MM-DD. Raises ValueError for anything else."""
    found = re.fullmatch(r'\s*(\d{4})(?:-(\d{1,2})(?:-(\d{1,2}))?)?\s*', str(value or ''))
    if not found:
        raise ValueError('%r is not a date: write 2018, 2018-07 or 2018-07-01' % value)
    year, month, day = int(found.group(1)), found.group(2), found.group(3)
    if day:
        return datetime.date(year, int(month), int(day))
    if month:
        first = datetime.date(year, int(month), 1)
        return (first.replace(day=28) + datetime.timedelta(days=4)).replace(day=1) - datetime.timedelta(days=1) if end else first
    return datetime.date(year, 12, 31) if end else datetime.date(year, 1, 1)


def periods(since, until, most=8):
    """[(first day, last day)] splitting since..until into whole years (several years each when there are more
    than `most`), else whole months, else equal spans - at most `most` of them (each is one search)."""
    years = until.year - since.year + 1
    if years > 1:
        step = -(-years // most)
        return [(max(since, datetime.date(y, 1, 1)), min(until, datetime.date(min(y + step - 1, until.year), 12, 31)))
                for y in range(since.year, until.year + 1, step)]
    months = (until.year - since.year) * 12 + until.month - since.month + 1
    if 1 < months <= most:
        out, first = [], since
        while first <= until:
            last = bound('%d-%02d' % (first.year, first.month), end=True)
            out.append((first, min(last, until)))
            first = last + datetime.timedelta(days=1)
        return out
    count = min(most, max(1, (until - since).days + 1))
    step = ((until - since).days + 1) / float(count)
    return [(since + datetime.timedelta(days=int(i * step)),
             min(until, since + datetime.timedelta(days=int((i + 1) * step) - 1))) for i in range(count)]


def first_published(page, listed):
    """(the publication date to go by, a note or '') from the page's own date and the date a search listed it
    under. A page is not indexed before it is written, so when they differ by more than two days the earlier
    is taken - a page stamped with today's date (Cridem) or a search date years late (Africanews, listed in
    2024 for a 2018 article) is said."""
    page_day, listed_day = parse_day(page), parse_day(listed)
    if not (page_day and listed_day) or abs((page_day - listed_day).days) <= 2:
        return page_day or listed_day, ''
    earlier = min(page_day, listed_day)
    return earlier, ('Dates disagree: the page says %s, the search listed it on %s - the earlier, %s, is taken as when '
                     'it was first published (relative dates below count from it)' % (page_day, listed_day, earlier))
