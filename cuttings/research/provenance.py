"""From checked copies of a picture: when it is known to exist, larger copies, and one origin verdict.

Dates are upper bounds ("seen no later than"), never when the picture was taken. The origin is one verdict
with its reasons (the subject's own site, then an agency, then the earliest dated copy): a copy dated after
the earliest one, a crop of ours or a larger-looking copy is never the origin for that alone. Only copies
picture_match confirmed count."""
import datetime
import re

from cuttings.media import timed_words
from cuttings.research import asset_evidence, picture_detail

COPY_KINDS = ('same', 'derived')
SHOWS_MORE = 0.1
WHOLE = 0.9           # a copy showing less of ours than this is a crop of ours: never the original
OLDER_DAYS = 30       # a picture seen this long before the story's date is an older picture
SAME_DAYS = 1         # dates this close are the same day (time zones, a release copied at once)
LARGER_TRIED = 2      # larger-looking copies whose detail is worth checking
# short names only as whole words: "epa" is inside "department" and "Nepal"
PICTURE_SITES = re.compile(r'reuters|apnews|getty|shutterstock|alamy|wikimedia|commons|flickr|associated press|'
                           r'agence|\b(?:ap|afp|epa)\b', re.I)
SOCIAL_SITES = ('instagram', 'facebook', 'x', 'twitter', 'tiktok', 'linkedin', 'youtube', 'pinterest', 'reddit',
                'threads', 'tumblr', 'telegram', 'vk', 'weibo')
SOCIAL_DOMAINS = ('instagram.com', 'facebook.com', 'x.com', 'twitter.com', 'tiktok.com', 'linkedin.com',
                  'youtube.com', 'pinterest.com', 'reddit.com', 'threads.net', 'threads.com', 'tumblr.com', 't.me')


def copies(cards):
    return [c for c in cards if (c.get('match') or {}).get('kind') in COPY_KINDS]


def is_social(card):
    """True for a post on a social network (anyone can repost a picture there)."""
    return timed_words.fold(card.get('site') or '') in SOCIAL_SITES or \
        asset_evidence.on_domain(card.get('address'), SOCIAL_DOMAINS)


def owner(card, entities):
    """The name of the entity whose own site (or own social account) the copy is on, or None. With the
    page's address and the entity's domains, the address decides; else the site's name must be the entity's."""
    site, title = timed_words.fold(card.get('site') or ''), timed_words.fold(card.get('title') or '')
    for entity in entities or []:
        names = [timed_words.fold(n) for n in [entity.get('name'), entity.get('wikidata_name')] +
                 list(entity.get('aliases') or []) if n]
        names = [n for n in names if len(n) >= 3 or n == timed_words.fold(entity.get('name') or '')]
        if is_social(card):
            if any(title.startswith(n + ' on ') for n in names):
                return entity['name']                      # "AMD on Instagram: ...": its own account
        elif card.get('address') and entity.get('domains'):
            if asset_evidence.on_domain(card['address'], entity['domains']):
                return entity['name']
        elif any(site == n or site.startswith(n + ' ') for n in names):
            return entity['name']
    return None


def scale(card, ours_size):
    """How many times our side the copy shows the same view at (what it shows outside ours does not count)."""
    if not (card.get('width') and card.get('height') and ours_size and ours_size[0] and ours_size[1]):
        return 0.0
    inside = max(0.0, 1 - (card.get('match') or {}).get('extra', 0.0))
    return (inside * card['width'] * card['height'] / float(ours_size[0] * ours_size[1])) ** 0.5


def _days(later, earlier):
    return (datetime.date.fromisoformat(later) - datetime.date.fromisoformat(earlier)).days


def summary(cards, ours_size, story_date=None, entities=(), source=None):
    """What the cards (carrying 'match' from picture_match.compare) say: {'checked', 'copies', 'not_compared',
    'earliest', 'origin': the verdict of origin() or None, 'larger': a copy verified to hold more detail,
    'enlarged': copies that only look larger, 'unverified': larger-looking copies not checked yet (best first),
    'shows_more': copies showing more of the picture, 'borders': copies that add borders or a frame,
    'older': days before the story or None}. entities: the profile's; source: where ours was downloaded."""
    found = copies(cards)
    dated = sorted((c for c in found if c.get('date')), key=lambda c: c['date'])
    earliest = dated[0] if dated else None
    whole = [c for c in found if c['match'].get('covers', 1.0) >= WHOLE]
    bigger = sorted((c for c in whole if scale(c, ours_size) >= picture_detail.MIN_SIDE_GAIN),
                    key=lambda c: -scale(c, ours_size))
    verdict = lambda c: (c.get('detail') or {}).get('verdict')  # noqa: E731
    older = None
    if earliest and story_date:
        gap = _days(story_date, earliest['date'])
        older = gap if gap >= OLDER_DAYS else None
    return {'checked': len(cards), 'copies': len(found), 'earliest': earliest, 'older': older,
            'not_compared': sum(1 for c in cards if (c.get('match') or {}).get('kind') == 'not checked'),
            'origin': origin(whole, earliest, entities, source),
            'larger': next((c for c in bigger if verdict(c) == 'more detail'), None),
            'enlarged': [c for c in bigger if verdict(c) == 'enlarged'],
            'unverified': [c for c in bigger if verdict(c) not in ('more detail', 'enlarged')][:LARGER_TRIED],
            'shows_more': [c for c in found if c['match'].get('extra', 0) > SHOWS_MORE and not c['match'].get('borders')],
            'borders': [c for c in found if c['match'].get('borders')]}


def origin(whole, earliest, entities=(), source=None):
    """One verdict: {'card' (None when it is where ours was downloaded), 'kind': own | source | agency |
    earliest, 'owner', 'confidence': likely | possible, 'reasons'}, or None when nothing qualifies. whole: the
    copies showing all of ours. A copy dated after the earliest one is never it."""
    first = earliest and earliest['date']
    in_time = [c for c in whole if not c.get('date') or not first or _days(c['date'], first) <= SAME_DAYS]

    def best(cards):
        cards = list(cards)
        return min((c for c in cards if c.get('date')), key=lambda c: c['date'], default=cards[0] if cards else None)

    def sure(card):          # undated, with an earlier dated copy elsewhere: the other party may have been first
        return 'likely' if card.get('date') or not earliest else 'possible'

    own = best(c for c in in_time if owner(c, entities))
    if own:
        who = owner(own, entities)
        reasons = ["on %s's own %s" % (who, 'account' if is_social(own) else 'site')]
        if own is earliest:
            reasons.append('the earliest dated copy')
        elif own.get('date') and earliest:
            reasons.append('dated the same day as the earliest copy')
        elif earliest:
            reasons.append('undated; the earliest dated copy is elsewhere')
        return {'card': own, 'kind': 'own', 'owner': who, 'confidence': sure(own), 'reasons': reasons}
    late_own = [c for c in whole if owner(c, entities)]
    by = next((e['name'] for e in entities or [] if asset_evidence.on_domain(source, e.get('domains'))), None)
    if by and not late_own:
        return {'card': None, 'kind': 'source', 'owner': by, 'confidence': 'likely' if not earliest else 'possible',
                'reasons': ["ours was downloaded from %s's own site" % by] +
                (['the earliest dated copy is elsewhere'] if earliest else [])}
    agency = best(c for c in in_time if not is_social(c) and
                  PICTURE_SITES.search('%s %s' % (c.get('site') or '', c.get('title') or '')))
    if agency:
        reasons = ['an agency, photo or Commons site'] + (['the earliest dated copy'] if agency is earliest else [])
        return {'card': agency, 'kind': 'agency', 'owner': None, 'confidence': sure(agency), 'reasons': reasons}
    if earliest is not None and any(earliest is c for c in whole):
        reasons = ['the earliest dated copy'] + (['a social post: it may be a repost'] if is_social(earliest) else [])
        if late_own:
            reasons.append("dated before the copies on %s's own site" % owner(late_own[0], entities))
        return {'card': earliest, 'kind': 'earliest', 'owner': None, 'confidence': 'possible', 'reasons': reasons}
    return None


def describe(card):
    size = '%dx%d' % (card['width'], card['height']) if card.get('width') else 'size unknown'
    when = card.get('date') or 'no date'
    return '%s (%s; %s, %s)' % (card.get('title') or 'untitled', card.get('site') or '?', when, size)


def report(found, story_date=None):
    """Lines saying what the copies show, for the reply."""
    not_compared = found.get('not_compared', 0)
    similar = found['checked'] - found['copies'] - not_compared
    notes = (['%d only similar' % similar] if similar else []) + \
        (['%d not compared: thumbnail not fetched' % not_compared] if not_compared else [])
    lines = ['Copies: %d of %d results checked are this picture%s.'
             % (found['copies'], found['checked'], ' (%s)' % '; '.join(notes) if notes else '')]
    if not found['checked']:
        lines.append('Google Lens listed no exact match: there is none it knows, or it could not fetch the picture '
                     'from its address. Nothing is concluded from it.')
    if found['earliest']:
        line = 'Earliest dated copy: %s.' % describe(found['earliest'])
        if found['older']:
            line += ' OLDER PICTURE: seen %d days before the story (%s).' % (found['older'], story_date)
        lines.append(line)
    elif found['copies']:
        lines.append('No copy has a date on Google.')
    verdict = found['origin']
    official = bool(verdict) and verdict['kind'] in ('own', 'source')
    if verdict:
        where = describe(verdict['card']) if verdict['card'] else 'where ours comes from'
        lines.append('Origin (%s): %s - %s.' % (verdict['confidence'], where, '; '.join(verdict['reasons'])))
    elif found['copies']:
        lines.append("Origin: not identified (no copy on the subject's own site or an agency, and the earliest "
                     "dated copy is a crop of ours or missing).")
    if found['larger']:
        detail = found['larger']['detail']
        lines.append('Larger copy, verified (more detail than ours, %.1f times our side): %s.%s'
                     % (detail['times'], describe(found['larger']),
                        ' download([%r]) saves it next to ours.' % detail['id'] if detail.get('id') else ''))
    for card in found['enlarged']:
        lines.append('Same picture, enlarged: %s holds no more detail than ours - not worth a download.' % describe(card))
    for card in [] if found['larger'] else found['unverified']:
        lines.append('Possibly larger, not verified (%s): %s.'
                     % ((card.get('detail') or {}).get('why') or 'not fetched', describe(card)))
    if found['shows_more']:
        most = max(found['shows_more'], key=lambda c: c['match'].get('extra', 0))
        lines.append('%s: %s shows more around it%s.' % (
            'Another framing' if official else 'Ours may be cropped', describe(most),
            " (ours is the subject's own: more likely its other framing or an added frame than a crop of ours)"
            if official else ''))
    if found['borders']:
        lines.append('%d cop%s add borders or a frame around it (not more of the picture).'
                     % (len(found['borders']), 'y' if len(found['borders']) == 1 else 'ies'))
    return lines


def short(card):
    """What is kept of a copy in the manifest."""
    keys = ('title', 'site', 'date', 'width', 'height', 'address', 'archived')
    return card and {k: card.get(k) for k in keys if card.get(k)}


def record(found, story_date=None):
    """The picture_search record of a manifest entry (also the reply's structured block)."""
    verdict, larger = found['origin'], found['larger']
    official = bool(verdict) and verdict['kind'] in ('own', 'source')
    return {'copies': found['copies'], 'checked': found['checked'], 'earliest': short(found['earliest']),
            'origin': verdict and dict(short(verdict['card']) or {}, kind=verdict['kind'], owner=verdict['owner'],
                                       confidence=verdict['confidence'], reasons=verdict['reasons']),
            'larger': larger and dict(short(larger), verified=True, times=larger['detail']['times'],
                                      id=larger['detail'].get('id'), picture=larger['detail'].get('picture')),
            'enlarged': [short(c) for c in found['enlarged']] or None,
            'ours_cropped': bool(found['shows_more']) and not official,
            'older_than_story': found['older'] and {'days': found['older'], 'story_date': story_date}}
