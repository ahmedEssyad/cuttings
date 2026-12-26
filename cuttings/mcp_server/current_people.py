"""Who holds a role now, from the entity's own recent material."""

import datetime
import re

from cuttings.mcp_server import profiles, searches, state
from cuttings.mcp_server.tools import official
from cuttings.media import mentions, timed_words
from cuttings.research import story_roles


PEOPLE_CHECK_DAYS = 7
DEFAULT_ROLES = ('chief executive officer', 'head of government', 'head of state', 'head coach', 'chairperson')
EVENT_WORDS = r'keynote|earnings|results|interview|conference|speech|event|launch|address|summit|announce'


def _video_texts(channel, limit_each=10):
    """[(date, title, description, url)] of a channel's newest uploads and live streams and its newest
    talks/events (full info: descriptions name who speaks; titles often do not)."""
    import yt_dlp
    picked, seen = [], set()
    for tab in ('videos', 'streams'):
        try:
            _, entries = official.channel_videos(channel, '', 200, tab)
        except Exception:
            continue
        events = [e for e in entries[limit_each:] if re.search(EVENT_WORDS, e.get('title') or '', re.I)]
        for entry in entries[:limit_each] + events[:8]:
            if entry['id'] not in seen:
                seen.add(entry['id'])
                picked.append(entry)

    def full(entry):
        try:
            with yt_dlp.YoutubeDL({'quiet': True, 'no_warnings': True, 'skip_download': True,
                                   'proxy': state.session.download_proxy()}) as ydl:
                info = ydl.extract_info('https://www.youtube.com/watch?v=%s' % entry['id'], download=False)
            day = info.get('upload_date') or ''
            return ('%s-%s-%s' % (day[:4], day[4:6], day[6:8]) if len(day) == 8 else '', info.get('title') or '',
                    info.get('description') or '', 'https://www.youtube.com/watch?v=%s' % entry['id'])
        except Exception:
            return None

    with state.ProjectPool(max_workers=6, thread_name_prefix='cuttings-people') as pool:
        return [found for found in pool.map(full, picked) if found]


def current_people(entity, force=False):
    """Who holds each of the entity's roles now, by its OWN recent material first (its YouTube channel: titles
    and descriptions of its newest uploads, streams and talks), else recent news headlines; newest mention
    wins. Wikidata only says which roles to look for: it can be years behind. Cached in the profile for
    PEOPLE_CHECK_DAYS. [{'role', 'name', 'source', 'date', 'evidence', 'url'}]"""
    cached = entity.get('people_now') or {}
    fresh = cached.get('checked') and (datetime.date.today() - datetime.date.fromisoformat(cached['checked'])).days \
        < PEOPLE_CHECK_DAYS
    if fresh and not force:
        return cached.get('people') or []
    roles = list(dict.fromkeys(p['role'] for p in entity.get('people') or [] if p['role'] != 'founder')) or list(DEFAULT_ROLES)
    found = {}
    channels = entity.get('youtube_channels') or []
    if channels:
        for date, title, description, url in sorted(_video_texts(channels[0]), key=lambda t: t[0], reverse=True):
            for role in roles:
                if role in found:
                    continue
                names = story_roles.role_mentions('%s\n%s' % (title, description), entity, role)
                if names:
                    found[role] = {'role': role, 'name': names[0], 'source': "%s's own YouTube channel" % entity['name'],
                                   'date': date, 'evidence': title[:100], 'url': url}
    for role in roles:
        if role in found or role not in ('chief executive officer', 'head coach', 'head of government', 'chairperson'):
            continue
        short_role = {'chief executive officer': 'CEO', 'head coach': 'coach', 'head of government': 'prime minister',
                      'chairperson': 'chairman'}[role]
        try:
            records = searches.news_records('%s %s' % (entity['name'], short_role), 20, time='past-month')
        except Exception:
            records = []
        for record in sorted(records, key=lambda r: r.get('published') or '', reverse=True):
            names = story_roles.role_mentions('%s\n%s' % (record.get('title') or '', record.get('snippet') or ''), entity, role)
            if names:
                found[role] = {'role': role, 'name': names[0], 'source': 'news (%s)' % (record.get('source') or 'headline'),
                               'date': (record.get('published') or '')[:10], 'evidence': (record.get('title') or '')[:100],
                               'url': record.get('link') or ''}
                break
    people = list(found.values())
    current = profiles.read_profile()
    for e in current.get('entities') or []:
        if timed_words.fold(e['name']) == timed_words.fold(entity['name']):
            e['people_now'] = {'checked': datetime.date.today().isoformat(), 'people': people}
            profiles.save_profile(current)
            break
    return people


def people_report(entity, people_now):
    """Lines: who holds each role by the entity's own recent material, then where Wikidata disagrees."""
    lines = []
    for p in people_now:
        lines.append('%s - %s, per %s (%s: "%s")' % (p['name'], p['role'], p['source'], p['date'] or 'undated', p['evidence']))
        listed = [w for w in entity.get('people') or [] if w['role'] == p['role'] and w.get('current')]
        if listed and all(timed_words.fold(w['name']) != timed_words.fold(p['name']) for w in listed):
            lines.append('  Wikidata still lists %s as %s: out of date - use %s.' % (
                ', '.join(w['name'] for w in listed), p['role'], p['name']))
    return lines


def with_current(people, people_now):
    """Wikidata's people, corrected by the newer check: who the check names is current; Wikidata's "current"
    holders of a role the check gives to someone else become former (end unknown)."""
    corrected = [dict(p) for p in people]
    for now in people_now:
        for p in corrected:
            if p['role'] == now['role'] and p.get('current') and timed_words.fold(p['name']) != timed_words.fold(now['name']):
                p['current'], p['end'] = False, p.get('end') or 'before %s' % (now['date'] or 'now')
        if not any(timed_words.fold(p['name']) == timed_words.fold(now['name']) for p in corrected):
            corrected.append({'name': now['name'], 'role': now['role'], 'start': None, 'end': None, 'current': True,
                              'source': now['source']})
        else:
            for p in corrected:
                if timed_words.fold(p['name']) == timed_words.fold(now['name']):
                    p['current'], p['end'], p['source'] = True, None, now['source']
    return corrected


def people_order(people):
    """Current people first, then the most recent former ones."""
    return sorted(people, key=lambda p: (not p.get('current'), p['role'] == 'founder',
                                         ''.join(chr(255 - ord(c)) for c in (p.get('start') or '0000'))))


def person_text(person):
    when = ('%s to %s' % (person['start'] or '?', person['end']) if person.get('end') else
            'since %s' % person['start'] if person.get('start') else
            'per %s' % person['source'] if person.get('source') else 'no dates on Wikidata')
    return '%s (%s%s%s)' % (person['name'], person['role'], ', ' + when if when else '',
                            '' if person.get('current') or person['role'] == 'founder' else ', former')


def people_named(text, people):
    """The listed people named in text (full name, or a surname of 4+ letters)."""
    forms = [{'name': p['name'], 'aliases': [p['name'].split()[-1]] if len(p['name'].split()) > 1 and
              len(p['name'].split()[-1]) >= 4 else []} for p in people]
    hits = mentions.mentions(text or '', forms)
    return [p for p in people if p['name'] in hits]


ROLE_WORDS = r'\b(?:ceo|chief|chair\w*|president|director|minister|coach|founder|head|executive|leader|manager|' \
             r'pdg|pr[ée]sident\w*|directeur|directrice|fondateur|ministre)\b|رئيس|مدير|مؤسس|وزير|مدرب'
