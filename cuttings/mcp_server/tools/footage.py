"""find_people_footage, reaction_footage, visual_ideas."""

import re

from cuttings.mcp_server import (
    app, asset_checks, candidates, claim_sources, current_people, footage_search, profiles, state)
from cuttings.research import asset_evidence, claim_checks, story_coverage, story_footage


@app.server.tool(structured_output=False)
def find_people_footage(who: str | None = None, subject: str | None = None, short: bool | None = None,
                        limit: int = 12) -> list:
    """Footage of people for the story: the people it is about speaking (interviews, speeches, press
    conferences) and the people it concerns (staff, customers, fans, citizens). who: names, comma-separated
    (default the profile entity's current key people); subject: what it is about (default the profile's
    entity). Several searches merged; only videos whose titles say they show people are kept. short=True
    searches reels and shorts; left out, it is True only when the project's main shape is tall (vertical
    videos fill a tall frame; short=False then searches the long ones)."""
    short = profiles.short_videos(short)
    subject = footage_search.script_subject(subject)
    language = profiles.read_profile().get('language') or 'en'
    groups = []
    if who:
        given = [n.strip() for n in who.split(',') if n.strip()]
        names = [n for n in given if story_footage.is_name(n)]
        groups = [n for n in given if n not in names]   # "shoppers", "Apple Store customers": not names
    else:
        entity = profiles.entity_with_facts(subject)
        checked = current_people.current_people(entity)
        people = current_people.people_order(current_people.with_current(entity.get('people') or [], checked))
        names = [p['name'] for p in people if p.get('current') and p['role'] != 'founder'][:2]
    phrases = story_footage.group_queries(groups, subject, language, limit=4 if names else 6) if groups else []
    if names or not groups:
        phrases += [p for p in story_footage.queries(story_footage.PEOPLE_QUERIES, subject, names, language) if p not in phrases]
    phrases = phrases[:6]
    # a group's own words count as cues ("shoppers" in a title shows shoppers); every title must be about the
    # subject, or name the people searched
    # each group's own people ("customers" of "Apple Store customers") count as cues, not its other words
    heads = [story_footage.group_head(g).lower() for g in groups]
    pattern = story_footage.PEOPLE_WORDS + ''.join('|\\b%s' % re.escape(h) for h in dict.fromkeys(heads) if len(h) >= 3)
    about = footage_search.subject_terms(subject) + [e for e in profiles.project_entities() if any(asset_evidence.found_in(g, [e]) for g in groups)]
    content = footage_search.footage(phrases, pattern, names, subject, short, min(max(1, limit), 24), 'people', about=about)
    if names and not who and isinstance(content[0], str):  # Wikidata can be behind: say where the names come from
        report = current_people.people_report(entity, checked)
        content[0] = content[0].replace('Names searched:', 'Names searched (%s; pass who= to choose):' % (
            'checked in its own recent material: ' + ' / '.join(report) if report else
            'from Wikidata, not confirmed by recent material - it can be out of date'), 1)
    return content


@app.server.tool(structured_output=False)
def reaction_footage(subject: str | None = None, short: bool = True, limit: int = 12) -> list:
    """Human reactions to the story: people reacting, crowds, street interviews, a room hearing the news,
    the people concerned answering. subject: the event in a few words (default the profile's entity).
    Several searches merged (reels and shorts by default: short=False for regular videos); only videos
    whose titles say they show reactions are kept."""
    subject = footage_search.script_subject(subject)
    limit = min(max(1, limit), 24)
    phrases = story_footage.queries(story_footage.REACTION_QUERIES, subject, (), profiles.read_profile().get('language') or 'en')
    content = footage_search.footage(phrases, story_footage.REACTION_WORDS, [], subject, short, limit, 'reactions')
    if len(candidates.ids_in(content)) >= 3:
        return content
    # too few real reactions: footage for the mood, labelled so - never presented as the event
    settings = footage_search.mood_settings(subject)
    pattern = '|'.join(r'\b%s' % re.escape(w) for phrase in settings for w in phrase.split() if len(w) >= 4)
    mood = footage_search.footage(settings, pattern, [], 'the atmosphere around %s' % subject, False, limit,
                    'MOOD footage (not the event: use it as atmosphere, never caption it as the event)')
    text = content[0] + '\n\nFew real reactions found. Mood footage for these settings (%s; set your own with profile '\
        'set mood=[...]):\n' % ', '.join(settings) + mood[0]
    return [text] + content[1:] + mood[1:]


@app.server.tool(structured_output=False)
def visual_ideas(beat: str) -> str:
    """Non-literal ideas for one story beat (a script line or a moment): what kind of beat it is (a fall,
    a rise, a record, money, a comparison, the future, uncertainty, a decision, people) and for each, ideas
    that are data (a counter, a chart), official material, people, archive or a visual metaphor, with the
    tool to find each. Then what the project already has for it (typed claims, assets that fit)."""
    found = story_coverage.visual_ideas(beat)
    lines = ['Beat: %s' % beat.strip()]
    if not found:
        lines.append('No pattern recognised: show the subject itself (official_media), the people it concerns '
                     '(find_people_footage), or the number behind it (claims, data_pack).')
    for kind, ideas in found:
        lines.append('\nA %s beat:' % kind)
        for idea_type, idea, where in ideas:
            lines.append('  [%s] %s -> %s' % (idea_type, idea, where))
    checks = [m for s, m in claim_checks.check_text(beat, claim_sources.all_claims()) if s == 'ok']
    main = footage_search.main_entity()
    want = profiles.read_profile().get('want', 'specific')
    entries = asset_checks.fresh([e for e in state.session.manifest() if e.get('type') in asset_checks.CHECKED_TYPES and e.get('file')])
    fitting = story_coverage.coverage_line(beat, profiles.project_entities(), main, entries, claim_sources.all_claims(), want)['have']
    lines.append('\nThe project already has: %s; %d exact and %d %s assets for it%s.' % (
        '; '.join(checks) if checks else 'no typed claim for its numbers', len(fitting['exact']), len(fitting['specific']),
        want, ' (%d not checked yet: check_assets)' % fitting['unchecked'] if fitting['unchecked'] else ''))
    lines.append('A metaphor is generic material on purpose: use it for the feeling of a beat, never as proof.')
    return '\n'.join(lines)
