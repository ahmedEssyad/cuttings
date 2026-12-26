"""Searches for footage of people, reactions and moods."""

import re

from mcp.server.mcpserver.exceptions import ToolError

from cuttings.mcp_server import failures, formatting, links, profiles, searches, state
from cuttings.mcp_server.saving import video_files
from cuttings.media import mentions, timed_words
from cuttings.research import asset_evidence, story_footage


# ------------------------------------------------------------------ people, reactions, story structure
def main_entity():
    entities = profiles.project_entities()
    return entities[0] if len(entities) == 1 else None


def script_subject(subject):
    if subject:
        return subject.strip()
    main = main_entity()
    if main is None:
        raise ToolError('Say what it is about (subject="..."), or add one entity to the profile (profile add_entity).')
    return main['name']


GOOGLE_FOOTAGE_SEARCHES = 2   # the rest of a footage search goes to YouTube's own search (no Google, in parallel)


def subject_terms(subject):
    """What a title must name to be about the subject: the profile's entity of that name (its other names
    and products), else the subject's own words of 4+ letters."""
    entity = profiles.entity_named(subject, profiles.project_entities()) if subject else None
    if entity:
        return [entity[0]]
    words = [w for w in re.findall(r'[^\W\d_][\w\-]{3,}', subject or '') if w.lower() not in story_footage.STOPWORDS]
    return [{'name': w, 'aliases': []} for w in words]


def footage(phrases, pattern, names, subject, short, limit, what, about=None):
    """Run several video searches, keep the results whose titles say they show `what`, best first. about:
    what a title must also name (entities or words, see _subject_terms) - a title with a cue word only
    ("... interview") is not enough. Titles of how-tos and job interviews are left out."""
    merged, keys, searched = [], {}, []
    google, youtube = phrases[:GOOGLE_FOOTAGE_SEARCHES], phrases[GOOGLE_FOOTAGE_SEARCHES:]
    pool = state.ProjectPool(max_workers=4, thread_name_prefix='cuttings-footage')
    later = [(phrase, pool.submit(searches.youtube_records, phrase, 10, short)) for phrase in youtube]
    found = []
    for phrase in google:
        try:
            records, _ = searches.video_records(phrase, short, 10, language=profiles.read_profile().get('language'),
                                        country=profiles.read_profile().get('country'))
        except ToolError as e:
            if not later:
                raise
            searched.append('%r (Google: %s)' % (phrase, formatting.short(str(e), 60)))
            continue
        except Exception:
            continue
        found.append((phrase + '', records))
    for phrase, future in later:
        try:
            found.append((phrase + ' (YouTube)', future.result(timeout=60)))
        except Exception as e:
            searched.append('%r (YouTube: %s)' % (phrase, formatting.short(failures.plain_error(e), 60)))
    pool.shutdown(wait=False)
    dropped = 0
    for phrase, records in found:
        searched.append('%r (%d)' % (phrase, len(records)))
        for record in records:
            # the same video found twice, once with its address still a Google link: same title and channel
            key = video_files.video_key(record['url'])
            twin = (timed_words.fold(record.get('title') or ''), timed_words.fold(record.get('channel') or ''))
            if key in keys or twin in keys:
                continue
            keys[key] = keys[twin] = record
            title = record.get('title') or ''
            if story_footage.off_topic(title) or (about and not asset_evidence.found_in(title, about) and not any(
                    mentions.fold_names(n) in mentions.fold_names(title) for n in names)):
                dropped += 1
                continue
            record['score'] = story_footage.footage_score(title, pattern, names) + \
                (1 if asset_evidence.found_in(title, [{'name': subject, 'aliases': []}]) else 0)
            merged.append(record)
    kept = sorted((r for r in merged if r['score'] >= 2), key=lambda r: -r['score'])[:limit]
    left_out = ('; %d left out: how-tos, job interviews or titles that name neither the subject nor the people'
                % dropped) if dropped else ''
    if not kept:
        return ['No %s found for %s (searched %s): no title says it shows that%s.' % (what, subject, ', '.join(searched),
                                                                                     left_out)]
    notes = {}
    for record in kept:
        found = [n for n in names if mentions.fold_names(n) in mentions.fold_names(record.get('title') or '')]
        cues = sorted(set(m.lower() for m in re.findall(pattern, record.get('title') or '', re.I)))[:3]
        notes[record['id']] = '; '.join(x for x in ('names %s' % ', '.join(found) if found else '',
                                                    'title says: %s' % ', '.join(cues) if cues else '') if x)
    job = links.look_up_links(kept)
    header = ('%d videos of %s for %s, best first (from %d searches: %s%s). Who is on screen is known only from the '
              'titles - faces are not recognised; look before using.%s' % (
                  len(kept), what, subject, len(searched), ', '.join(searched), left_out,
                  ' Names searched: %s.' % ', '.join(names) if names else ''))
    return searches.video_content(kept, job, header, notes)


def mood_settings(subject):
    """Where reactions to this kind of entity happen, from the profile (mood) or from the entity's own data:
    listed on an exchange -> a trading floor; a head coach -> a stadium; a head of government or state -> the
    street and parliament; always a newsroom and people watching the news."""
    chosen = list(profiles.read_profile().get('mood') or [])
    if not chosen:
        entity = profiles.project_entities(subject)[0]
        roles = {p['role'] for p in entity.get('people') or []}
        if entity.get('tickers'):
            chosen += ['stock exchange trading floor', 'traders watching market screens']
        if 'head coach' in roles:
            chosen += ['fans in stadium reaction']
        if roles & {'head of government', 'head of state'}:
            chosen += ['crowd in the street', 'parliament session']
    return chosen + ['newsroom', 'people watching the news on TV']
