"""stock_series."""

import datetime
import io
import os

from mcp.server.mcpserver import Image
from mcp.server.mcpserver.exceptions import ToolError

from cuttings.mcp_server import app, browsing, claim_sources, failures, state, transcripts
from cuttings.mcp_server.tools import claims
from cuttings.research import stocks


@app.server.tool(structured_output=False)
def stock_series(ticker: str, range: str = '1d', day: str | None = None, interval: str | None = None) -> list:
    """Real stock prices for an on-screen chart, from Yahoo Finance. ticker: e.g. NVDA, ANT, AAPL, MC.PA,
    or the company's name (the reply says which ticker it was read as; when several companies or listings
    match and none is it by name, they are listed). range: 1d, 5d, 1m, 3m, 6m, ytd, 1y, 5y or max (bars of 1 min,
    5 min, 30 min, 1 day...). day: one trading day instead (YYYY-MM-DD, e.g. a first day of trading),
    in the finest bars still kept (1-minute bars for about 30 days). interval overrides the bar size.
    Saves CSV (time, open, high, low, close, volume, in the exchange's local time) and JSON in data/,
    returns the key figures (open, high, low, close with times) and a chart to look at."""
    text = (ticker or '').strip()
    if not text:
        raise ToolError('Give a ticker such as NVDA, or a company name.')
    if interval and interval not in stocks.INTERVALS:
        raise ToolError('interval must be one of %s.' % ', '.join(stocks.INTERVALS))
    when = None
    if day:
        try:
            when = datetime.date.fromisoformat(day.strip())
        except ValueError:
            raise ToolError('day must be a date like 2026-11-19.')
        if when > datetime.date.today():
            raise ToolError('%s has not happened yet.' % day)
    elif range not in stocks.RANGES:
        raise ToolError('range must be one of %s.' % ', '.join(stocks.RANGES))

    read_as = []        # a company's name: the ticker it was read as, said in the reply

    def suggest(reason):
        """The ticker of the company named, when the name is one company's; else the matches as an error."""
        found = stocks.matches(browsing.fetch_json(stocks.search_url(text)))
        if not found:
            raise ToolError('No prices for %r (%s), and no company or ticker matches it.' % (text, reason))
        listed = lambda some: '\n'.join('%s  %s (%s, %s)' % one for one in some)
        named = stocks.the_company(found, text)
        if not named or read_as:
            raise ToolError('No prices for %r. Matching tickers - call again with one:\n%s' % (text, listed(found)))
        others = [one for one in found if one != named[0]]
        read_as.append('%r read as %s (%s, %s).%s' % (
            text, named[0][0], named[0][1], named[0][2],
            ' Not it? Other matches:\n%s' % listed(others) if others else ''))
        return named[0][0]

    asked = text
    if not stocks.valid_ticker(text):
        text = suggest('not a ticker')
    tries = [interval] if interval else (list(stocks.DAY_INTERVALS) if when else [stocks.RANGES[range][1]])
    meta = rows = None
    last_error = ''
    while tries:
        bars = tries.pop(0)
        unknown = None
        try:
            data = browsing.fetch_json(stocks.chart_url(text, None if when else range, bars, when))
            meta, rows = stocks.parse_chart(data, when)
            interval = bars
            break
        except stocks.NoData as e:
            last_error = str(e)
            if 'delisted' in last_error or 'not found' in last_error.lower():
                unknown = last_error
        except Exception as e:  # 404 for an unknown ticker; 422 when the bars are no longer kept
            last_error = failures.plain_error(e)
            if '404' in last_error:
                unknown = 'unknown ticker'
        if unknown:         # a word that could be a ticker and is not one: the company of that name, once
            text = suggest(unknown)
            tries.insert(0, bars)
    if rows is None:
        raise ToolError('No prices for %s%s: %s.' % (asked if asked == text else text.upper(), ' on %s (a weekend or holiday?)' % when if when else '', last_error))
    rows, untraded = stocks.drop_untraded_start(rows, interval)
    info = stocks.summary(meta, rows)
    symbol = info['symbol'] or text.upper()
    label = when.isoformat() if when else stocks.RANGE_NAMES[range]
    bars = stocks.BAR_NAMES.get(interval, interval)
    # the official close (closing auction included) and the previous trading day's close are in the daily
    # bars, not in the intraday ones
    last_day = when or stocks.local_time(rows[-1][0], meta).date()
    try:
        change = stocks.day_change(browsing.fetch_json(stocks.daily_url(text, last_day)), last_day)
    except Exception:
        change = None
    info['day_change'] = dict(change, date=change['date'].isoformat(), previous_date=change['previous_date'] and
                              change['previous_date'].isoformat()) if change else None
    folder = state.session.project_dir('data')
    base = os.path.join(folder, '%s %s %s' % (state.session.images.sanitize_filename(symbol), label, bars))
    transcripts.write_text(base + '.csv', stocks.to_csv(rows, meta))
    transcripts.write_text(base + '.json', stocks.to_json(rows, meta, info))
    title = '%s  %s  (%s bars, %s, %s)' % (symbol, label, bars, info['exchange'] or '', info['currency'] or '')
    chart = stocks.draw_chart(rows, meta, title)
    chart.save(base + '.png')
    state.session.add_to_manifest({'type': 'data', 'file': base + '.csv', 'source_url': stocks.QUOTE_PAGE % symbol,
                             'site': stocks.SOURCE, 'title': '%s prices, %s' % (symbol, label), 'interval': interval,
                             'official_close': change['close'] if change and change['final'] else None,
                             'previous_close': change['previous_close'] if change else None,
                             'license_hint': 'market data from Yahoo Finance (may be delayed) - for reference; check '
                                             'its terms before broadcast'})
    money = lambda v: '-' if v is None else '%.2f' % v
    lines = read_as + ['%s%s - %s, %s bars, %d points, times in %s (%s)' % (
                 symbol, ' (%s)' % info['name'] if info.get('name') else '', label, bars, info['points'],
                 info['timezone'], info['exchange']),
             'First %s at %s, last %s at %s, change %s%%' % (money(info['open']), info['first_time'],
                                                             money(info['close']), info['last_time'], info['change_pct']),
             'High %s at %s, low %s at %s, volume %s' % (money(info['high']), info['high_time'], money(info['low']),
                                                         info['low_time'], '{:,}'.format(int(info['volume'] or 0))),
             'Files: %s.csv (for the editor), .json, .png' % base]
    if change:
        day = change['date'].isoformat()
        if change['final']:
            lines.append('Official close %s: %s (the daily bar, with the closing auction; the last %s bar is %s)'
                         % (day, money(change['close']), bars, money(info['close'])))
        else:
            lines.append('%s so far: %s (the market is still open: not a close yet)' % (day, money(change['close'])))
        if change['previous_close'] is not None:
            lines.append('Day change %s: %+.2f (%+.2f%%) against the previous close %s (%s)%s' % (
                day, change['change'], change['change_pct'], money(change['previous_close']),
                change['previous_date'].isoformat(), '' if change['final'] else ', so far'))
        else:
            first = info['open']
            lines.append('Day change %s: no previous close (the first trading day on record); from the first trade '
                         '%s to %s: %+.2f%%' % (day, money(first), money(change['close']),
                                                (change['close'] - first) / first * 100 if first else 0))
    if untraded:
        lines.append('Left out: %d bar(s) before the first trade, with no volume (e.g. %s at %s - an indicated or '
                     'offering price, not a trade)' % (len(untraded), money(untraded[0][4]),
                                                      stocks.local_time(untraded[0][0], meta).strftime('%H:%M')))
    # the close before the chart's first bar - not "the previous close" (that is the day before the last
    # one, above); a share whose first trade is inside the chart has none
    listed_in_chart = untraded or (meta.get('firstTradeDate') or 0) >= rows[0][0] - 86400
    if info.get('previous_close') and not when and range != '1d' and not listed_in_chart:
        lines.append('Close before the chart starts: %s' % money(info['previous_close']))
    step = max(1, len(rows) // 24)
    several_a_day = interval.endswith('m') and not interval.endswith('mo')
    stamp = '%H:%M' if when or range == '1d' else '%d %b %H:%M' if several_a_day else '%d %b'
    lines.append('Sample: ' + ', '.join('%s %s' % (stocks.local_time(r[0], meta).strftime(stamp), money(r[4]))
                                        for r in rows[::step]))
    lines.append('Data: Yahoo Finance (may be delayed); in the video, credit it and say the time zone.')
    info['bars'] = bars
    typed = claim_sources.stock_claims(symbol, info.get('name'), info, change, meta, bool(when) or range == '1d')
    if typed:
        claims.add_claims(typed)
        lines.append('Typed claims saved (%s): %s - check_script uses them to catch a low used as a close.' % (
            len(typed), ', '.join(c['definition'] for c in typed)))
    out = io.BytesIO()
    chart.save(out, 'JPEG', quality=85)
    return ['\n'.join(lines), Image(data=out.getvalue(), format='jpeg')]
