"""Stock prices for on-screen charts: Yahoo Finance's public chart data (the same as its website charts),
saved as CSV/JSON for the video editor, with a chart picture for a quick look."""

import csv
import datetime
import io
import json
import re
from urllib.parse import quote, urlencode

CHART_URL = 'https://query1.finance.yahoo.com/v8/finance/chart/%s?%s'
SEARCH_URL = 'https://query2.finance.yahoo.com/v1/finance/search?%s'
QUOTE_PAGE = 'https://finance.yahoo.com/quote/%s'
SOURCE = 'Yahoo Finance'

# range name -> (Yahoo range, bar size). Yahoo keeps 1-minute bars for about 30 days.
RANGES = {'1d': ('1d', '1m'), '5d': ('5d', '5m'), '1m': ('1mo', '30m'), '3m': ('3mo', '1d'),
          '6m': ('6mo', '1d'), 'ytd': ('ytd', '1d'), '1y': ('1y', '1d'), '5y': ('5y', '1wk'), 'max': ('max', '1mo')}
INTERVALS = ('1m', '2m', '5m', '15m', '30m', '60m', '90m', '1d', '1wk', '1mo')
# for a given day: the finest bars Yahoo still has, first to last
DAY_INTERVALS = ('1m', '2m', '5m', '15m', '30m', '60m', '1d')
TICKER = re.compile(r'^[A-Za-z0-9.\-^=]{1,15}$')


def valid_ticker(ticker):
    return bool(TICKER.match(ticker or ''))


def chart_url(ticker, range_name=None, interval=None, day=None):
    """Address of the chart data: a range ('1d', '5d', '1m', ...) or one trading day (datetime.date)."""
    params = {'interval': interval, 'includePrePost': 'false', 'events': 'div,split'}
    if day is not None:
        # the whole calendar day in UTC plus a margin both sides; points are kept by exchange-local date
        start = datetime.datetime(day.year, day.month, day.day, tzinfo=datetime.timezone.utc)
        params['period1'] = int((start - datetime.timedelta(hours=14)).timestamp())
        params['period2'] = int((start + datetime.timedelta(hours=38)).timestamp())
    else:
        params['range'] = RANGES[range_name][0]
    return CHART_URL % (quote(ticker.upper(), safe='^=.-'), urlencode(params))


def search_url(text):
    return SEARCH_URL % urlencode({'q': text, 'quotesCount': 6, 'newsCount': 0})


def matches(data):
    """[(symbol, name, exchange, type)] from a search reply."""
    return [(q.get('symbol'), q.get('longname') or q.get('shortname') or '', q.get('exchDisp') or q.get('exchange') or '',
             q.get('quoteType') or '') for q in (data or {}).get('quotes') or [] if q.get('symbol')]


LEGAL_WORDS = {'inc', 'incorporated', 'corp', 'corporation', 'co', 'company', 'plc', 'pbc', 'ltd', 'limited', 'llc',
               'sa', 'se', 'ag', 'nv', 'spa', 'ab', 'asa', 'oyj', 'kk', 'holdings', 'holding', 'group', 'the', 'class',
               'a', 'b', 'c', 'common', 'stock', 'ordinary', 'shares', 'adr'}


def _name_words(text):
    return [word for word in re.sub(r"[^\w&']+", ' ', (text or '').lower()).split()]


def the_company(found, text):
    """The matches that are the company named itself, Yahoo's first choice first: its name is the text, give
    or take the words of a legal form ('Anthropic, PBC', 'Apple Inc.'). Funds and products built on it
    ('Direxion Daily Anthropic Bull 2X ETF') only contain the name, so they are not it. A short name for a
    longer one ('LVMH' for 'LVMH Moët Hennessy - Louis Vuitton') counts when every match that starts with
    it has that one name: the listings of one company."""
    asked = [word for word in _name_words(text) if word not in LEGAL_WORDS]
    if not asked:
        return []
    names = [(match, [word for word in _name_words(match[1]) if word not in LEGAL_WORDS]) for match in found]
    exact = [match for match, words in names if words == asked]
    if exact:
        return exact
    starting = [(match, words) for match, words in names if words[:len(asked)] == asked]
    if starting and len(starting) == len(found) and all(words == starting[0][1] for _, words in starting):
        return [match for match, _ in starting]
    return []


class NoData(Exception):
    pass


def parse_chart(data, day=None):
    """(meta, rows) from a chart reply; rows are (unix time, open, high, low, close, volume) with a price.
    day: keep only the bars of that exchange-local date."""
    chart = (data or {}).get('chart') or {}
    if chart.get('error'):
        raise NoData((chart['error'] or {}).get('description') or str(chart['error']))
    results = chart.get('result') or []
    if not results:
        raise NoData('no data')
    result = results[0]
    meta = result.get('meta') or {}
    quote_data = ((result.get('indicators') or {}).get('quote') or [{}])[0]
    rows = []
    series = [quote_data.get(key) or [] for key in ('open', 'high', 'low', 'close', 'volume')]
    for index, stamp in enumerate(result.get('timestamp') or []):
        values = [column[index] if index < len(column) else None for column in series]
        if values[3] is None:
            continue
        if day is not None and local_time(stamp, meta).date() != day:
            continue
        rows.append((int(stamp),) + tuple(values))
    if not rows:
        raise NoData('no prices for that period')
    return meta, rows


def drop_untraded_start(rows, interval):
    """Intraday bars before the first trade (no volume, e.g. an IPO's offering price shown before trading
    opened) are not prices anyone traded at: left out. Returns (rows, the bars left out)."""
    if not interval.endswith('m'):
        return rows, []
    first = next((i for i, r in enumerate(rows) if r[5]), None)
    if not first:
        return rows, []
    return rows[first:], rows[:first]


def local_time(stamp, meta):
    """The exchange's local time of a bar. Its time zone (America/New_York) is used for each bar's own
    date: Yahoo's gmtoffset is today's offset, which is an hour off for bars before a change of clocks."""
    zone = meta.get('exchangeTimezoneName')
    if zone:
        try:
            from zoneinfo import ZoneInfo
            return datetime.datetime.fromtimestamp(stamp, ZoneInfo(zone)).replace(tzinfo=None)
        except Exception:
            pass
    return datetime.datetime.fromtimestamp(stamp + int(meta.get('gmtoffset') or 0), datetime.timezone.utc).replace(tzinfo=None)


RANGE_NAMES = {'1d': '1 day', '5d': '5 days', '1m': '1 month', '3m': '3 months', '6m': '6 months',
               'ytd': 'year to date', '1y': '1 year', '5y': '5 years', 'max': 'all time'}
BAR_NAMES = {'1m': '1-minute', '2m': '2-minute', '5m': '5-minute', '15m': '15-minute', '30m': '30-minute',
             '60m': '1-hour', '90m': '90-minute', '1d': 'daily', '1wk': 'weekly', '1mo': 'monthly'}


def daily_url(ticker, last_day, days=15):
    """Daily bars for the `days` calendar days up to last_day: the day's official close and the close of
    the trading day before it (weekends and holidays skipped)."""
    start = datetime.datetime(last_day.year, last_day.month, last_day.day, tzinfo=datetime.timezone.utc)
    params = {'interval': '1d', 'includePrePost': 'false', 'events': 'div,split',
              'period1': int((start - datetime.timedelta(days=days)).timestamp()),
              'period2': int((start + datetime.timedelta(days=2)).timestamp())}
    return CHART_URL % (quote(ticker.upper(), safe='^=.-'), urlencode(params))


def day_change(data, day, now=None):
    """The day's close against the previous trading day's close, from daily bars:
    {'date', 'close', 'final', 'previous_date', 'previous_close', 'change', 'change_pct'} - previous_* None
    on a first trading day; final False while that day's market is still open. None without that day."""
    try:
        meta, rows = parse_chart(data)
    except NoData:
        return None
    closes = [(local_time(r[0], meta).date(), r[4]) for r in rows]
    today = [c for d, c in closes if d == day]
    if not today:
        return None
    before = [(d, c) for d, c in closes if d < day]
    regular = ((meta.get('currentTradingPeriod') or {}).get('regular') or {})
    now = now if now is not None else datetime.datetime.now(datetime.timezone.utc).timestamp()
    still_open = bool(regular.get('start')) and regular['start'] <= now < regular.get('end', 0) and \
        local_time(int(now), meta).date() == day
    result = {'date': day, 'close': today[-1], 'final': not still_open, 'previous_date': None,
              'previous_close': None, 'change': None, 'change_pct': None}
    if before:
        previous_day, previous = before[-1]
        result.update(previous_date=previous_day, previous_close=previous, change=today[-1] - previous,
                      change_pct=round((today[-1] - previous) / previous * 100, 2) if previous else None)
    return result


def summary(meta, rows):
    """Key figures: first and last price with times, high, low, change, volume."""
    first, last = rows[0], rows[-1]
    opened = first[1] if first[1] is not None else first[4]
    high = max(r[2] if r[2] is not None else r[4] for r in rows)
    low = min(r[3] if r[3] is not None else r[4] for r in rows)
    high_row = max(rows, key=lambda r: r[2] if r[2] is not None else r[4])
    low_row = min(rows, key=lambda r: r[3] if r[3] is not None else r[4])
    previous = meta.get('chartPreviousClose') or meta.get('previousClose')
    return {'symbol': meta.get('symbol'), 'exchange': meta.get('fullExchangeName') or meta.get('exchangeName'),
            'currency': meta.get('currency'), 'timezone': meta.get('exchangeTimezoneName') or meta.get('timezone'),
            'name': meta.get('longName') or meta.get('shortName'),
            'first_time': local_time(first[0], meta).isoformat(sep=' ', timespec='minutes'), 'open': opened,
            'last_time': local_time(last[0], meta).isoformat(sep=' ', timespec='minutes'), 'close': last[4],
            'high': high, 'high_time': local_time(high_row[0], meta).isoformat(sep=' ', timespec='minutes'),
            'low': low, 'low_time': local_time(low_row[0], meta).isoformat(sep=' ', timespec='minutes'),
            'change_pct': round((last[4] - opened) / opened * 100, 2) if opened else None,
            'previous_close': previous,
            'volume': sum(r[5] or 0 for r in rows), 'points': len(rows)}


def to_csv(rows, meta):
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(['time_local', 'unix_time', 'open', 'high', 'low', 'close', 'volume'])
    for stamp, o, h, l, c, v in rows:
        writer.writerow([local_time(stamp, meta).isoformat(sep=' ', timespec='minutes'), stamp]
                        + ['' if x is None else round(x, 4) for x in (o, h, l, c)] + ['' if v is None else int(v)])
    return out.getvalue()


def to_json(rows, meta, info):
    return json.dumps({'source': SOURCE, 'summary': info,
                       'points': [{'time': local_time(r[0], meta).isoformat(timespec='minutes'), 'close': r[4],
                                   'open': r[1], 'high': r[2], 'low': r[3], 'volume': r[5]} for r in rows]},
                      ensure_ascii=False, indent=1)


def draw_chart(rows, meta, title, width=1000, height=520):
    """A plain line chart (PIL image) so the prices can be looked at; the editor makes the real one."""
    from PIL import Image, ImageDraw, ImageFont
    image = Image.new('RGB', (width, height), 'white')
    draw = ImageDraw.Draw(image)
    try:
        font, small = ImageFont.load_default(size=22), ImageFont.load_default(size=16)
    except TypeError:
        font = small = ImageFont.load_default()
    left, right, top, bottom = 80, width - 30, 60, height - 50
    prices = [r[4] for r in rows]
    low, high = min(prices), max(prices)
    span = (high - low) or max(abs(high) * 0.01, 0.01)
    low, high = low - span * 0.05, high + span * 0.05
    x = lambda i: left + (right - left) * i / max(1, len(rows) - 1)
    y = lambda p: bottom - (bottom - top) * (p - low) / (high - low)
    draw.text((left, 18), title, fill='black', font=font)
    for fraction in (0, 0.25, 0.5, 0.75, 1):
        price = low + (high - low) * fraction
        draw.line([(left, y(price)), (right, y(price))], fill=(230, 230, 230))
        draw.text((8, y(price) - 9), ('%.2f' % price)[:8], fill=(90, 90, 90), font=small)
    for i in sorted({0, len(rows) // 2, len(rows) - 1}):
        stamp = local_time(rows[i][0], meta)
        label = stamp.strftime('%H:%M') if len({local_time(r[0], meta).date() for r in rows}) == 1 else stamp.strftime('%d %b')
        draw.text((min(x(i), right - 50) - 10, bottom + 12), label, fill=(90, 90, 90), font=small)
    colour = (22, 140, 70) if prices[-1] >= prices[0] else (200, 40, 40)
    draw.line([(x(i), y(p)) for i, p in enumerate(prices)], fill=colour, width=3)
    draw.text((right - 230, height - 26), 'Data: ' + SOURCE, fill=(120, 120, 120), font=small)
    return image


def history_url(ticker, now=None):
    """All daily bars Yahoo has (with adjusted closes). Not range=max: measured, Yahoo then answers with
    3-month bars (169 rows for INTC instead of 11,770 days)."""
    now = int(now if now is not None else datetime.datetime.now(datetime.timezone.utc).timestamp())
    params = {'interval': '1d', 'period1': 0, 'period2': now + 86400, 'includePrePost': 'false', 'events': 'div,split'}
    return CHART_URL % (quote(ticker.upper(), safe='^=.-'), urlencode(params))


def daily_history(data):
    """(meta, [(date, close, adjusted close, high, low)]) in date order, days without a close left out."""
    chart = (data or {}).get('chart') or {}
    if chart.get('error'):
        raise NoData((chart['error'] or {}).get('description') or 'no data')
    result = (chart.get('result') or [None])[0] or {}
    meta = result.get('meta') or {}
    if meta.get('dataGranularity') not in (None, '1d'):
        raise NoData('Yahoo answered with %s bars instead of daily ones' % meta['dataGranularity'])
    stamps = result.get('timestamp') or []
    indicators = result.get('indicators') or {}
    quote_ = (indicators.get('quote') or [{}])[0] or {}
    closes = quote_.get('close') or []
    adjusted = ((indicators.get('adjclose') or [{}])[0] or {}).get('adjclose') or closes
    highs, lows = quote_.get('high') or [None] * len(closes), quote_.get('low') or [None] * len(closes)
    days = []
    for stamp, close, adj, high, low in zip(stamps, closes, adjusted, highs, lows):
        if close is None:
            continue
        row = (local_time(stamp, meta).date(), close, adj if adj is not None else close, high, low)
        if days and days[-1][0] == row[0]:
            days[-1] = row
        else:
            days.append(row)
    if not days:
        raise NoData('no daily prices')
    return meta, days
