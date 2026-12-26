"""Claims from a price history: the largest fall since, rank, lows and highs."""

import datetime


# ------------------------------------------------------------------ history: designed moments
def history(days, day):
    """Comparisons for one trading day from daily history [(date, close, adjusted close)] in date order:
    {'date', 'close', 'previous_date', 'previous_close', 'change', 'change_pct', 'first_date',
     'fall_since' / 'rise_since': (date, change_pct) of the last day with a larger move in the same direction,
     or None when no day in the data had one, 'rank' (1 = largest move that way in the data), 'days',
     'lowest_close_since' / 'highest_close_since': (date, adjusted close) or None, 'high_52w', 'low_52w',
     'ytd_change_pct'}. Percent changes use adjusted closes (splits would otherwise look like crashes);
    prices are as traded."""
    index = next((i for i, d in enumerate(days) if d[0] == day), None)
    if index is None:
        raise ValueError('no trading on %s in the data' % day)
    if index == 0:
        raise ValueError('%s is the first day in the data: nothing to compare with' % day)
    changes = [None] + [(days[i][2] / days[i - 1][2] - 1) * 100 if days[i - 1][2] else None
                        for i in range(1, len(days))]
    change = changes[index]
    falling = change < 0
    since = None
    for i in range(index - 1, 0, -1):
        if changes[i] is not None and ((changes[i] <= change) if falling else (changes[i] >= change)):
            since = (days[i][0], round(changes[i], 2))
            break
    same_way = sorted((c for c in changes if c is not None and (c < 0) == falling), reverse=not falling)
    rank = 1 + sum(1 for c in same_way if (c < change if falling else c > change))
    adjusted = days[index][2]
    lower = next(((days[i][0], days[i][2]) for i in range(index - 1, -1, -1) if days[i][2] <= adjusted), None)
    higher = next(((days[i][0], days[i][2]) for i in range(index - 1, -1, -1) if days[i][2] >= adjusted), None)
    year_ago = day - datetime.timedelta(days=365)
    window = [d[2] for d in days[:index] if d[0] >= year_ago]
    year_end = [d for d in days[:index] if d[0].year < day.year]
    result = {'date': day, 'close': days[index][1], 'previous_date': days[index - 1][0],
              'previous_close': days[index - 1][1], 'change': days[index][1] - days[index - 1][1],
              'change_pct': round(change, 2), 'first_date': days[0][0], 'days': len(days),
              'rank': rank, 'moves_that_way': len(same_way),
              'lowest_close_since': lower, 'highest_close_since': higher,
              'high_52w': max(window) if window else None, 'low_52w': min(window) if window else None,
              'ytd_change_pct': round((adjusted / year_end[-1][2] - 1) * 100, 2) if year_end and year_end[-1][2] else None}
    result['fall_since' if falling else 'rise_since'] = since
    return result


def history_claims(entity, facts, source, source_url, exchange_time=''):
    """Typed claims from history(): each with its definition, as-of date and how it was computed."""
    day = facts['date'].isoformat()
    first = facts['first_date'].isoformat()
    computed = '%s, computed from daily adjusted closes %s to %s' % (source, first, day)
    made = []

    def add(definition, value, unit, note='', as_of=day, how=computed):
        made.append({'entity': entity, 'metric': 'share price', 'definition': definition, 'value': value, 'unit': unit,
                     'as_of': as_of, 'source': how, 'source_url': source_url, 'note': note, 'data_start': first})

    direction = 'fall' if facts['change_pct'] < 0 else 'rise'
    since = facts.get('fall_since' if direction == 'fall' else 'rise_since')
    if since:
        add('largest_%s_since' % direction, since[0].isoformat(), 'date',
            'the %+.2f%% of %s is the largest one-day %s since %s (%+.2f%% that day)'
            % (facts['change_pct'], day, direction, since[0].isoformat(), since[1]))
    else:
        add('largest_%s_since' % direction, first, 'date',
            'the %+.2f%% of %s is the largest one-day %s in the data, which starts on %s: it says nothing about '
            'earlier years' % (facts['change_pct'], day, direction, first))
    add('rank_%s' % direction, facts['rank'], 'rank', 'number %d of %d %s days since %s'
        % (facts['rank'], facts['moves_that_way'], 'down' if direction == 'fall' else 'up', first))
    for key, definition in (('lowest_close_since', 'lowest_close_since'), ('highest_close_since', 'highest_close_since')):
        if facts.get(key) and (key == 'lowest_close_since') == (direction == 'fall'):
            add(definition, facts[key][0].isoformat(), 'date', 'adjusted close %.2f on %s' % (facts[key][1], facts[key][0]))
    if facts.get('high_52w') is not None:
        add('high_52w', round(facts['high_52w'], 2), 'adjusted price')
        add('low_52w', round(facts['low_52w'], 2), 'adjusted price')
    if facts.get('ytd_change_pct') is not None:
        add('ytd_change_pct', facts['ytd_change_pct'], '%')
    return made
