"""data_pack."""

import datetime
import io
import json
import os

from mcp.server.mcpserver.exceptions import ToolError

from cuttings.mcp_server import app, browsing, failures, state, transcripts
from cuttings.mcp_server.tools import claims
from cuttings.research import claim_history, stocks


# ------------------------------------------------------------------ data for designed moments
@app.server.tool(structured_output=False)
def data_pack(ticker: str, day: str, compare: list[str] | None = None) -> str:
    """The numbers a designed moment needs for one trading day, each saved as a typed claim with its exact
    meaning and source: previous close -> close (before/after), the day change, the largest one-day fall
    (or rise) since when, its rank in all the data, the lowest/highest close since when, the 52-week range
    and the year so far - computed from Yahoo Finance's daily history (adjusted for splits). When no earlier
    day had a larger move, it says the data starts on a given date and proves nothing before it (a "worst
    since 1974" needs a source that goes back that far). compare: other tickers or indices for the same day
    (^GSPC S&P 500, ^IXIC Nasdaq, ^SOX chip index). Saves the daily series (CSV) and the pack (JSON) in data/."""
    try:
        when = datetime.date.fromisoformat((day or '').strip())
    except ValueError:
        raise ToolError('day must be a date like 2026-10-30.')
    symbol = (ticker or '').strip().upper()
    if not stocks.valid_ticker(symbol):
        raise ToolError('Give a ticker such as INTC (stock_series with a company name lists them).')
    try:
        meta, days = stocks.daily_history(browsing.fetch_json(stocks.history_url(symbol), limit=40 * 1024 * 1024))
        facts = claim_history.history([(d[0], d[1], d[2]) for d in days], when)
    except (stocks.NoData, ValueError) as e:
        raise ToolError('No pack for %s on %s: %s.' % (symbol, when, failures.plain_error(e)))
    name = meta.get('longName') or meta.get('shortName') or ''
    entity = '%s (%s)' % (name, symbol) if name else symbol
    currency = meta.get('currency') or ''
    url = stocks.QUOTE_PAGE % symbol
    row = next(d for d in days if d[0] == when)
    made = [{'entity': entity, 'metric': 'share price', 'definition': definition, 'value': value, 'unit': unit,
             'as_of': as_of, 'source': stocks.SOURCE + ' (daily bars)', 'source_url': url, 'note': note}
            for definition, value, unit, as_of, note in (
                ('close', facts['close'], currency, when.isoformat(), 'official close (daily bar)'),
                ('previous_close', facts['previous_close'], currency, facts['previous_date'].isoformat(), ''),
                ('day_change', round(facts['change'], 4), currency, when.isoformat(), ''),
                ('day_change_pct', round((facts['close'] / facts['previous_close'] - 1) * 100, 2), '%', when.isoformat(),
                 'from the closes as traded' if abs((facts['close'] / facts['previous_close'] - 1) * 100 - facts['change_pct']) > 0.05
                 else ''),
                ('intraday_high', row[3], currency, when.isoformat(), 'from the daily bar'),
                ('intraday_low', row[4], currency, when.isoformat(), 'from the daily bar')) if value is not None]
    made += claim_history.history_claims(entity, facts, stocks.SOURCE, url)
    lines = ['%s on %s (%s data, %d trading days since %s):' % (entity, when, stocks.SOURCE, facts['days'],
                                                                 facts['first_date']),
             'Before -> after: %s %.2f (close %s) -> %.2f (close %s): %+.2f (%+.2f%%)' % (
                 currency, facts['previous_close'], facts['previous_date'], facts['close'], when, facts['change'],
                 facts['change_pct'])]
    direction = 'fall' if facts['change_pct'] < 0 else 'rise'
    since = facts.get('fall_since' if direction == 'fall' else 'rise_since')
    if since:
        lines.append('Largest one-day %s since %s (%+.2f%% that day); number %d of %d %s days in the data.' % (
            direction, since[0], since[1], facts['rank'], facts['moves_that_way'], 'down' if direction == 'fall' else 'up'))
    else:
        lines.append('Largest one-day %s in all the data, which starts on %s: true since then; it proves nothing '
                     'about earlier years.' % (direction, facts['first_date']))
    for key, label in (('lowest_close_since', 'Lowest close since'), ('highest_close_since', 'Highest close since')):
        if facts.get(key) and ((key == 'lowest_close_since') == (direction == 'fall')):
            lines.append('%s %s (adjusted close %.2f then).' % (label, facts[key][0], facts[key][1]))
    if facts.get('high_52w') is not None:
        lines.append('52 weeks before: adjusted closes between %.2f and %.2f; year so far %s.' % (
            facts['low_52w'], facts['high_52w'], '%+.2f%%' % facts['ytd_change_pct'] if facts.get('ytd_change_pct') is not None else '-'))
    compared = []
    for other in compare or []:
        other = other.strip().upper()
        try:
            other_meta, other_days = stocks.daily_history(browsing.fetch_json(stocks.daily_url(other, when)))
            closes = [d for d in other_days if d[0] <= when]
            if closes[-1][0] != when or len(closes) < 2:
                raise ValueError('no trading on %s' % when)
            pct = round((closes[-1][2] / closes[-2][2] - 1) * 100, 2)
            other_name = other_meta.get('longName') or other_meta.get('shortName') or other
            made.append({'entity': '%s (%s)' % (other_name, other), 'metric': 'price', 'definition': 'day_change_pct',
                         'value': pct, 'unit': '%', 'as_of': when.isoformat(), 'source': stocks.SOURCE + ' (daily bars)',
                         'source_url': stocks.QUOTE_PAGE % other, 'note': ''})
            compared.append('%s %+.2f%%' % (other_name, pct))
        except Exception as e:
            compared.append('%s: %s' % (other, failures.plain_error(e)))
    if compared:
        lines.append('Same day: ' + '; '.join(compared))
    claims.add_claims(made)
    folder = state.session.project_dir('data')
    base = os.path.join(folder, '%s %s pack' % (state.session.images.sanitize_filename(symbol), when))
    out = io.StringIO()
    writer = __import__('csv').writer(out)
    writer.writerow(['date', 'close', 'adjusted_close', 'change_pct'])
    previous = None
    for d in days:
        writer.writerow([d[0].isoformat(), '%.4f' % d[1], '%.4f' % d[2],
                         '' if previous is None else '%.4f' % ((d[2] / previous - 1) * 100)])
        previous = d[2]
    transcripts.write_text(base + ' history.csv', out.getvalue())
    transcripts.write_text(base + '.json', json.dumps({'entity': entity, 'day': when.isoformat(), 'claims': made},
                                           indent=2, ensure_ascii=False, default=str))
    state.session.add_to_manifest({'type': 'data', 'file': base + '.json', 'source_url': url, 'site': stocks.SOURCE,
                             'title': '%s data pack %s' % (symbol, when),
                             'license_hint': 'market data from Yahoo Finance - for reference; check its terms before broadcast'})
    lines.append('%d typed claims saved (claims list); files: %s.json, %s history.csv' % (len(made), base, base))
    return '\n'.join(lines)
