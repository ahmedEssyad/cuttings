"""Visual beats and how well each line of a script is covered."""

import re

from cuttings.media import timed_words
from cuttings.research import (
    asset_evidence, claim_checks, claim_numbers, claim_spans, line_evidence)


# ------------------------------------------------------------------ visual ideas for a beat
BEATS = [
    ('fall', r'\bfell|\bfall|\bdrop|\bplung|\bcrash|\bslump|\bdeclin|\blost|\bloss|\bcollaps|\bworst|\bdown\b|chut|baiss|'
             r'انخفض|هبط|تراجع|انهيار|خسار|أسوأ',
     [('data', 'the line drawn live from the previous level to the new one, the drop marked', 'stock_series / data_pack'),
      ('data', 'a counter running down from before to after (typed claims: previous close -> close)', 'claims'),
      ('metaphor', 'something falling or giving way: dominoes, an elevator going down, a crumbling wall', 'falling dominoes'),
      ('people', 'faces watching screens, a quiet room after the news', 'reaction_footage')]),
    ('rise', r'\brose|\brise|\bjump|\bsurg|\bsoar|\bgain|\bgrow|\bgrowth|\brecord high|\bbest\b|\bup\b|hauss|'
             r'ارتفع|قفز|نمو|صعود|أفضل',
     [('data', 'a bar or line growing to its new height, the before value ghosted', 'data_pack'),
      ('metaphor', 'something climbing or filling: a rocket launch, a rising tide, stairs', 'rocket launch slow motion'),
      ('people', 'celebration: applause, a bell ringing, raised hands', 'reaction_footage')]),
    ('history', r'\bsince\b|\bin \d+ years|\bdecades?\b|\bfirst time|\brecord\b|\bever\b|\bhistor|depuis|منذ|عقود|تاريخ',
     [('data', 'a timeline jumping back to the last time it happened, the date on screen (typed claim *_since)', 'data_pack'),
      ('archive', 'archive pictures from that year (search_commons with the year)', 'search_commons'),
      ('metaphor', 'a calendar flipping back, an old newspaper', 'calendar pages flipping')]),
    ('money', r'\$|€|£|\bbillion|\bmillion|\brevenue|\bprofit|\bvalue|\bcost|\bprice|مليار|مليون|إيرادات|أرباح|قيمة',
     [('data', 'the number large on screen with its source and date (a typed claim)', 'claims'),
      ('metaphor', 'scale made physical: stacks, a scale tipping, a vault', 'money stacks counting machine'),
      ('official', 'the official document or slide the number comes from (official_media, screenshot)', 'official_media')]),
    ('comparison', r'\bvs\.?\b|\bversus|\bcompared|\bthan\b|\bwhile\b|\bagainst|\bbut\b|\byet\b|\bdespite|\bcontre|'
                   r'\bmais\b|بينما|مقارنة|لكن|رغم',
     [('data', 'two values side by side, or a split screen of both sides', 'data_pack compare'),
      ('metaphor', 'two paths, a seesaw, before/after wipe', 'split screen before after')]),
    ('future', r'\bwill\b|\bexpect|\bforecast|\bguidance|\boutlook|\bnext\b|\bplan|\bprévoi|\bperspective|'
               r'يتوقع|توقعات|القادم|خطة',
     [('metaphor', 'a road ahead, fog, a horizon, a countdown', 'road into fog'),
      ('official', 'the company or authority saying it (keynote, press conference)', 'official_media videos'),
      ('data', 'the forecast against what was expected (typed claims: guidance vs estimates)', 'claims')]),
    ('uncertainty', r'\brisk|\bfear|\bworr|\buncertain|\bquestion|\bdoubt|\bwarn|\binquiet|\bcrainte|مخاوف|قلق|غموض|تحذير',
     [('metaphor', 'storm clouds, a tightrope, a flickering light', 'storm clouds timelapse'),
      ('people', 'people thinking, hands on heads, a silent office', 'reaction_footage')]),
    ('decision', r'\bannounc|\bdecid|\blaunch|\bunveil|\bsign|\bapprov|\bvote|\bannonc|\bd[ée]cid|أعلن|قرار|أطلق|وقع',
     [('official', 'the announcement itself: the stage, the document, the room', 'official_media'),
      ('people', 'the person deciding, named (find_people_footage)', 'find_people_footage'),
      ('metaphor', 'a gavel, a switch flipped, a door opening', 'door opening light')]),
    ('people', r'\bjobs?\b|\bworkers|\bemployees|\bcustomers|\bpeople\b|\bfamilies|\bemplois|\bsalari|وظائف|موظفين|عمال|الناس',
     [('people', 'the people concerned at work or at home (find_people_footage)', 'find_people_footage'),
      ('data', 'one figure stands for many: icons filling the screen', 'claims')]),
]


def visual_ideas(beat):
    """[(kind of beat, [(type, idea, where to find it)])] for a story beat; several kinds can apply."""
    found = []
    for kind, pattern, ideas in BEATS:
        if re.search(pattern, claim_numbers.normalise(beat or ''), re.I):
            found.append((kind, ideas))
    return found


# ------------------------------------------------------------------ what a line needs, what the project has
REFERS = r"\b(?:it|its|it[’']s|they|their|them|he|his|him|she|her|the (?:company|firm|group|club|team|stock|shares|" \
         r"government|ministry|city|country|party|brand|chipmaker|maker|bank|league|band|school|university)|il|elle|son|sa|" \
         r"ses|leur|leurs|l[’']entreprise|le groupe|la soci[ée]t[ée]|le club)\b|الشركة|المجموعة|النادي|الحكومة|سهمها"
ELSEWHERE = r"\b(?:too|also|as well|rivals?|peers?|competitors?|other|others|the (?:sector|industry|market|index|" \
            r"league|region|country|world)|aussi|[ée]galement|concurrents?|le secteur|le march[ée]|l[’']indice)\b|" \
            r"أيضا|أيضًا|المنافسين|القطاع|السوق|المؤشر"


def line_subject(text, entities, main=None, about=None):
    """The listed entities a line is about: the ones it names; else the project's main entity ("$146 billion
    of market value disappeared" is the company's), unless the line points elsewhere ("Chip stocks fell too",
    "rivals", "the sector", "the index"). about: what the script says the line is about (names, or "none")."""
    if about is not None:
        wanted = [about] if isinstance(about, str) else list(about)
        if any(str(a).strip().lower() in ('none', '-', '') for a in wanted):
            return []
        found = []
        for name in wanted:
            found += [e for e in entities if asset_evidence.found_in(name, [e]) or
                      timed_words.fold(name) == timed_words.fold(e['name'])] or [{'name': name, 'aliases': []}]
        return found
    named = line_evidence.line_entities(text, entities)
    if named:
        return named
    if main is not None and not re.search(ELSEWHERE, text or '', re.I):  # pointing elsewhere wins: ask (about)
        return [main]
    return []


def line_needs(text, entities, main=None, about=None):
    """{'entities', 'numbers', 'spans', 'terms'} a script line asks the picture and the data for."""
    return {'entities': line_subject(text, entities, main, about), 'numbers': claim_numbers.numbers(text),
            'spans': claim_spans.spans(text), 'terms': line_evidence.distinctive_terms(text, entities)}


def shots_needed(text, words_per_second=2.5, shot_seconds=2.5):
    """How many shots a line needs on screen: its spoken length over a shot's length (at least 1)."""
    import math
    words = len((text or '').split())
    return max(1, int(math.ceil(words / float(words_per_second) / float(shot_seconds))))


def asset_fits(entry, entity_name, want):
    """'exact'/'specific'/... when the asset shows the entity at least as specifically as wanted, else None."""
    verdict = ((entry.get('evidence') or {}).get('verdicts') or {}).get(entity_name)
    if not verdict or verdict.get('shows') is not True:
        return None
    level = verdict.get('specificity')
    return level if asset_evidence.level_rank(level) <= asset_evidence.level_rank(want) else None


def coverage_line(text, entities, main, entries, known_claims, want='specific', used=None, need=None, about=None):
    """One line's coverage. Assets fitting it (exact ones first: they name the line's product or event) are
    assigned up to the shots it needs, never one already used by an earlier line (pass the same `used` set
    along the script). {'needs', 'need', 'assigned', 'have': {'exact', 'specific', 'unchecked'}, 'checks', 'gaps'}"""
    used = set() if used is None else used
    needs = line_needs(text, entities, main, about)
    need = need or shots_needed(text)
    have = {'exact': [], 'specific': [], 'unchecked': 0}
    terms = [timed_words.fold(t) for t in needs['terms'] if timed_words.fold(t)]
    for entry in entries:
        name = entry.get('id') or entry['file']
        verdicts = (entry.get('evidence') or {}).get('verdicts') or {}
        if needs['entities'] and not any(e['name'] in verdicts for e in needs['entities']):
            have['unchecked'] += 1
            continue
        for entity in needs['entities']:
            level = asset_fits(entry, entity['name'], want)
            if not level:
                continue
            words = timed_words.fold(((entry.get('evidence') or {}).get('picture_text') or '') + ' ' +
                                     asset_evidence.metadata_text(entry))
            (have['exact'] if terms and any(t in words for t in terms) else have['specific']).append(name)
            break
    assigned = [n for n in have['exact'] + have['specific'] if n not in used][:need]
    used.update(assigned)
    results = claim_checks.check_text(text, known_claims, [e['name'] for e in needs['entities']])
    gaps = []
    if not needs['entities']:
        gaps.append('about no listed entity: %d shot%s to choose by eye (visual_ideas), or say what it is about'
                    % (need, '' if need == 1 else 's'))
    else:
        names = ', '.join(e['name'] for e in needs['entities'])
        if len(assigned) < need:
            gaps.append('needs %d shot%s of %s, has %d not used by earlier lines%s' % (
                need, '' if need == 1 else 's', names, len(assigned),
                ' (%d assets not checked for it yet: check_assets)' % have['unchecked'] if have['unchecked'] else ''))
        if needs['terms'] and not any(a in have['exact'] for a in assigned):
            gaps.append('nothing shows %s' % ', '.join(needs['terms'][:3]))
    for severity, message in results:
        if severity != 'ok':
            gaps.append(message)
    return {'needs': needs, 'need': need, 'assigned': assigned, 'have': have, 'checks': results, 'gaps': gaps}
