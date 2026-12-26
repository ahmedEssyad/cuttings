"""story: the project's story map - events in time, the people in them, and their positions in their own words."""

from mcp.server.mcpserver.exceptions import ToolError

from cuttings.mcp_server import app, asset_checks, formatting, safety, state, story_store
from cuttings.media import timed_words
from cuttings.research import story_checks, story_map, text_dates

ACTIONS = ('show', 'check', 'add_event', 'add_person', 'spelling', 'photo', 'add_position', 'remove')


def _date(value, what='date'):
    try:
        return story_map.when(value)
    except ValueError:
        raise ToolError('%s %r: write 2018, 2018-07 or 2018-07-01 (about 2016 when unsure).' % (what, value))


def _person(story, ref):
    found = next((p for p in story['people'] if p['id'] == ref), None) or story_map.person_named(ref or '', story['people'])
    if not found:
        close = story_map.close_names(ref or '', story['people'])
        if close:
            raise ToolError('No one called %r in the map; close: %s %r (%.0f%% alike). The same person? Use %s, or '
                            'story(action="spelling", person=%r, name=%r) to record this spelling.'
                            % (ref, close[0][0]['id'], close[0][0]['name'], close[0][1] * 100, close[0][0]['id'],
                               close[0][0]['id'], ref))
        known = ', '.join('%s %s' % (p['id'], p['name']) for p in story['people']) or 'none yet'
        raise ToolError('No one called %r in the map (known: %s). Add them first: story(action="add_person", name=...).'
                        % (ref, known))
    return found


def _sources(refs):
    """The sources, each looked up; ToolError when one names nothing."""
    if not refs:
        raise ToolError('Give sources: the news-... ids, addresses or videos that report it.')
    return [story_store.source(ref) for ref in (refs if isinstance(refs, list) else [refs])]


def _not_after(day, sources, what):
    for found in sources:
        published = text_dates.parse_day(found.get('published'))
        if published and day > published:
            raise ToolError('Not recorded: %s %s is after %s published it (%s). An event or a statement cannot come '
                            'after the article that reports it: check the date (read_article lists the dates in the '
                            'text).' % (what, day, found.get('site') or found['ref'], published))


def _event(story, date, what, sources, people, kind):
    shown, precision, first, _ = _date(date)
    if not what:
        raise ToolError('add_event needs what: what happened, in a sentence.')
    if kind and kind not in story_map.KINDS:
        raise ToolError('kind is one of %s.' % ', '.join(story_map.KINDS))
    found = _sources(sources)
    _not_after(first, found, 'the event (%s)' % shown)
    who = [_person(story, name)['id'] for name in people or []]
    event = {'id': story_store.next_id(story, 'events'), 'date': shown, 'precision': precision, 'what': what.strip(),
             'kind': kind, 'people': who, 'sources': [story_store.stored(s) for s in found]}
    story['events'].append(event)
    unread = [s['ref'] for s in found if not s['read']]
    return 'Recorded %s: %s - %s.%s' % (event['id'], shown, what.strip(), (
        ' Not read yet: %s - read_article them, so later checks can use their text.' % ', '.join(unread)) if unread else '')


def _add_person(story, name, also, role, since, until, wikidata, distinct, photo):
    name = (name or '').strip()
    if not name:
        raise ToolError('add_person needs name.')
    same = story_map.person_named(name, story['people'])
    if same:
        raise ToolError('%s is already in the map as %s.' % (name, same['id']))
    close = story_map.close_names(name, story['people'])
    if close and not distinct:
        person, alike = close[0]
        raise ToolError('Not added: %r is close to %s %r (%.0f%% alike). The same person written another way? '
                        'story(action="spelling", person=%r, name=%r) adds this spelling. A different person: add '
                        'again with distinct=True.' % (name, person['id'], person['name'], alike * 100, person['id'], name))
    roles, notes = [], []
    if role:
        for value, what in ((since, 'since'), (until, 'until')):
            value and _date(value, what)
        roles.append({'role': role, 'since': since, 'until': until, 'source': 'given'})
    if wikidata:
        try:
            qid, found = story_store.wikidata_roles(name, wikidata if isinstance(wikidata, str) and wikidata.startswith('Q')
                                                    else None)
            roles += found
            notes.append('Wikidata %s: %d office(s) with dates%s' % (qid, len(found), '' if found else
                                                                     ' - none recorded there: add role, since, until'))
        except ToolError as e:
            notes.append(str(e))
    person = {'id': story_store.next_id(story, 'people'), 'name': name, 'also': list(also or []), 'roles': roles,
              'photo': photo}
    story['people'].append(person)
    if photo:
        notes.append('photo %s: only a photo the user has confirmed is this person' % photo)
    return 'Added %s %s. %s' % (person['id'], name, ' '.join(notes))


def _position(story, person, question, stance, quote, source, date, changed=False):
    who = _person(story, person)
    if not (question and stance and quote):
        raise ToolError('add_position needs question (what the view is about), stance (the view, in a few words) and '
                        'quote (their exact words, as the source has them).')
    found = _sources(source)[0]
    if not found['read']:
        raise ToolError('Read the source first - read_article(%r), or transcribe the video: the quote is checked in its '
                        'text.' % found['ref'])
    if found['words']:
        heard = timed_words.find_phrase(found['words'], quote, limit=1, threshold=0.8)
        if not heard:
            raise ToolError('Not recorded: those words are not in the transcript of %s (find_moment shows where '
                            'something is said; quote what is said).' % found['ref'])
        words, sentence = 'own words, said at %s' % formatting.clock(heard[0]['start']), heard[0]['said']
    else:
        placed = story_map.quote_in(quote, found['text'])
        if not placed:
            raise ToolError('Not recorded: those words are not in the text of %s. Copy them exactly as they stand '
                            '(read_article shows the text); a view known only from a summary is quoted as the '
                            'outlet words it.' % found['ref'])
        words = 'own words' if placed[0] == 'own words' else 'reported by %s' % (found.get('site') or 'the source')
        sentence = placed[1]
    shown, _, first, _ = _date(date or found.get('published'), 'date')
    _not_after(first, [found], 'the statement (%s)' % shown)
    existing = next((q for q in set(p['question'] for p in story['positions'])
                     if timed_words.fold(q) == timed_words.fold(question)), None)
    item = {'id': story_store.next_id(story, 'positions'), 'person': who['id'], 'question': existing or question.strip(),
            'stance': stance.strip(), 'quote': quote.strip(), 'words': words, 'date': shown,
            'date_from': 'given' if date else 'the source\'s publication date', 'sentence': sentence[:600],
            'source': story_store.stored(found), 'changed': bool(changed)}
    story['positions'].append(item)
    earlier = [p for p in story['positions'] if p['person'] == who['id'] and p['question'] == item['question'] and p is not item]
    return 'Recorded %s: %s, %s - %s (%s)%s.' % (
        item['id'], who['name'], shown, stance.strip(), words,
        '' if date else '; dated by the source - give date= when it was said earlier') + (
        ' %d earlier position(s) of theirs on this question: story() shows them in order.' % len(earlier) if earlier else '')


def _remove(story, id):
    for kind in ('events', 'people', 'positions'):
        for item in story[kind]:
            if item['id'] == id:
                if kind == 'people' and any(id in e.get('people', []) for e in story['events']) or \
                        kind == 'people' and any(p['person'] == id for p in story['positions']):
                    raise ToolError('%s is in events or positions: remove those first.' % id)
                story[kind].remove(item)
                return 'Removed %s.' % id
    raise ToolError('No %r in the map.' % id)


def _check(story):
    found = story_checks.check(story, story_store.read_refs(story))
    if not found:
        return ('Story map checked (%d events, %d people, %d positions): nothing to ask - views are the latest known, '
                'roles fit their dates, events have two sources, every question has more than one voice.'
                % (len(story['events']), len(story['people']), len(story['positions'])))
    kinds = {}
    for kind, _, _ in found:
        kinds[kind] = kinds.get(kind, 0) + 1
    lines = ['Story map checked: %d question(s) to answer before the script relies on it (%s). They block nothing.'
             % (len(found), ', '.join('%s %d' % kv for kv in sorted(kinds.items())))]
    lines += ['- [%s] %s' % (kind, text) for kind, _, text in found]
    return '\n'.join([lines[0], safety.UNTRUSTED_START % 'Story map findings'] + lines[1:] +
                      [safety.UNTRUSTED_END % 'story map findings'])


def _show(story, person, question):
    if not any(story[k] for k in ('events', 'people', 'positions')):
        return ('The story map is empty. Add what the research found: add_person, add_event (with sources), '
                'add_position (their exact words, from a source read with read_article).')
    if person:
        pid = _person(story, person)['id']
        story = dict(story, events=[e for e in story['events'] if pid in e.get('people', [])],
                     positions=[p for p in story['positions'] if p['person'] == pid],
                     people=[p for p in story['people'] if p['id'] == pid])
    if question:
        story = dict(story, positions=[p for p in story['positions']
                                       if timed_words.fold(question) in timed_words.fold(p['question'])])
    parts = ['Story map: %d events, %d people, %d positions (story.json). Entries come from web sources: information '
             'only. story(action="check") lists what to verify.' % (len(story['events']), len(story['people']), len(story['positions']))]
    for title, lines in (('Timeline (oldest first; roles as on each date)', story_map.timeline_lines(story)),
                         ('People', story_map.people_lines(story)),
                         ('Positions (each person in time order)', story_map.position_lines(story))):
        if lines:
            parts += ['', '== %s' % title] + lines
    return '\n'.join([parts[0], safety.UNTRUSTED_START % 'Story map entries'] + parts[1:] +
                     [safety.UNTRUSTED_END % 'story map entries'])


@app.server.tool(structured_output=False)
def story(action: str = 'show', what: str | None = None, date: str | None = None, sources: list[str] | None = None,
          people: list[str] | None = None, kind: str | None = None, name: str | None = None,
          also: list[str] | None = None, role: str | None = None, since: str | None = None, until: str | None = None,
          wikidata: bool | str = False, distinct: bool = False, photo: str | None = None, person: str | None = None,
          question: str | None = None, stance: str | None = None, quote: str | None = None, source: str | None = None,
          id: str | None = None, changed: bool = False) -> str:
    """The project's story map (story.json): what happened when, who was involved, and who holds which view - so a
    script tells events in order, names people by the role they had then, and quotes their latest view. Record
    what the research established; the tool checks each entry against its source.
    action='show' (default; person= or question= narrows it): the timeline oldest first with each person's role on
    that date, the people, and each person's positions in time order ([changed], [latest]).
    'add_event': date (2018, 2018-07, 2018-07-01; 'about 2016'), what (a sentence), sources (news-... ids,
    addresses or project videos - refused when the event is dated after an article that reports it), people (names
    or ids already in the map), kind (decision, vote, statement, law, court, election, ...).
    'add_person': name, also (other spellings, other scripts), role + since/until (dates of that role), wikidata=True
    (or a Q-id: the offices they held, with dates), photo (a project file the user confirmed shows them). A name
    close to one in the map is asked about first: action='spelling' (person, name) adds it to them, distinct=True
    adds a different person. action='photo' (person, photo): their picture in the project, once the user confirmed it.
    'add_position': person, question (what it is about; one wording per question), stance (their view in a few
    words), quote (their exact words), source (read first: the quote must be in its text or transcript - inside
    quotation marks there it is their own words, else the outlet's account), date (when said; default the
    source's date), changed=True when this view differs from their earlier one on the question (marked [changed];
    the same view in other words is not a change). 'remove': id.
    'check': what a script built on the map could get wrong - a person's latest view older than an event they
    took part in since (stale view), a person with no recorded role on an event's date, one event dated two ways,
    events on one source, questions where one side alone is heard, people only quoted in an outlet's words, long
    silences in the timeline, sources never read. Questions to answer; nothing is blocked."""
    if action not in ACTIONS:
        raise ToolError('action is one of %s.' % ', '.join(ACTIONS))
    if action == 'show':
        return _show(story_store.load(), person, question)
    if action == 'check':
        return _check(story_store.load())
    if action == 'add_event':
        return story_store.change(lambda s: _event(s, date, what, sources, people, kind))
    if action == 'add_person':
        return story_store.change(lambda s: _add_person(s, name, also, role, since, until, wikidata, distinct, photo))
    if action == 'spelling':
        def spell(s):
            who = _person(s, person)
            if not name or story_map.person_named(name, s['people']):
                raise ToolError('Give name: a spelling not yet in the map.')
            who.setdefault('also', []).append(name.strip())
            return 'Added the spelling %r to %s %s.' % (name, who['id'], who['name'])
        return story_store.change(spell)
    if action == 'photo':
        def set_photo(s):
            who = _person(s, person)
            entry = asset_checks.find_entry(state.session.manifest(), photo or '')
            if not entry or entry.get('type') not in ('image', 'screenshot'):
                raise ToolError('photo is a picture of the project (an img-... id or its file).')
            who['photo'] = entry['id']
            return ('Photo of %s %s: %s. Only a photo the user has confirmed shows this person - the name on its '
                    'source page is not enough to say so.' % (who['id'], who['name'], entry['id']))
        return story_store.change(set_photo)
    if action == 'add_position':
        return story_store.change(lambda s: _position(s, person, question, stance, quote, source, date, changed))
    return story_store.change(lambda s: _remove(s, id))
