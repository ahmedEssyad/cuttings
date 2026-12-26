"""Dates of assets and the evidence for one line of a script."""

import datetime
import re

from cuttings.media import timed_words
from cuttings.research import asset_evidence


# ------------------------------------------------------------------ when the asset is from
def picture_date(path):
    """The camera's date (EXIF DateTimeOriginal) as YYYY-MM-DD, or None."""
    try:
        from PIL import Image
        with Image.open(path) as picture:
            exif = picture.getexif()
            value = exif.get_ifd(0x8769).get(36867) or exif.get(306)
        found = re.match(r'(\d{4}):(\d{2}):(\d{2})', str(value or ''))
        return '%s-%s-%s' % found.groups() if found else None
    except Exception:
        return None


def asset_date(entry, path=None):
    """(date, where it comes from): the camera, the video's upload, the page's publication."""
    taken = picture_date(path) if path and entry.get('type') == 'image' else None
    if taken:
        return taken, 'taken (camera)'
    for key, label in (('published', 'published'), ('upload_date', 'uploaded'), ('date', 'dated')):
        value = str(entry.get(key) or '')
        found = re.match(r'(\d{4})-?(\d{2})-?(\d{2})', value)
        if found:
            return '%s-%s-%s' % found.groups(), label
    return None, None


def with_picture_search(evidence, search):
    """evidence with what search_by_picture found (an entry's picture_search record): the day the picture
    was seen by, when earlier than the asset's date; and for an OLDER PICTURE, 'exact' lowered to 'specific'
    with the reason (a file photo shows the company or its product, not this event). Claude's own answers
    (tag_asset) stand."""
    search = search or {}
    out = dict(evidence)
    seen = (search.get('earliest') or {}).get('date')
    if seen and (not out.get('date') or seen < out['date']):
        out['date'], out['date_source'] = seen, 'seen by then (search_by_picture)'
    older = search.get('older_than_story')
    out['file_photo'] = older or None
    if older:
        note = 'file photo: seen %d days before the story' % older['days']
        verdicts = {}
        for name, verdict in (out.get('verdicts') or {}).items():
            if name not in (out.get('model') or {}):
                verdict = dict(verdict, reasons=[r for r in verdict.get('reasons') or [] if r != note] + [note])
                if verdict.get('specificity') == 'exact':
                    verdict['specificity'] = 'specific'
            verdicts[name] = verdict
        out['verdicts'] = verdicts
    return out


# words that say the line happens now: an older picture under them misleads
NOW_WORDS = re.compile(
    r"\b(?:today|tonight|yesterday|this (?:morning|afternoon|evening|week)|just (?:announced|unveiled|launched|"
    r"released|revealed|now)|newly|latest|new(?!\s+(?:york|zealand|delhi|jersey|orleans|mexico|england|hampshire|"
    r"south|year))|aujourd'hui|cette semaine|ce matin|hier|vient d['e]|viennent d['e]|nouveau|nouvelle|nouvel)\b"
    r"|اليوم|هذا الأسبوع|أمس|جديد", re.I)


# ------------------------------------------------------------------ does the asset fit its line?
def line_entities(text, entities):
    return [e for e in entities if asset_evidence.found_in(text, [e])]


TITLES = set('ceo cfo coo cto chief president chairman chairwoman chair director minister coach mr mrs ms dr sir '
             'prime king queen prince pdg président ministre'.split())


def distinctive_terms(text, entities):
    """Product, model or event names in a line: words with digits or capitals beyond the first word
    ('Core Ultra 9 285K', 'Computex', 'A770'), entity names left out."""
    names = set()
    for e in entities:
        names.update(timed_words.fold(n) for n in [e['name']] + list(e.get('aliases') or []))
    terms = []
    for e in entities:  # the entity's own name is not a product or event name ("Real Madrid ... Copa del Rey")
        for form in sorted([e['name']] + list(e.get('aliases') or []), key=len, reverse=True):
            if form:
                text = re.sub(r'(?i)\b%s\b' % re.escape(form), ' ', text or '')
    pattern = r"[A-Za-z][\w\-]*\d[\w\-]*|\d+[A-Za-z][\w\-]*|(?<![\w-])[A-Z][a-zA-Z]*(?:-[A-Za-z]+)+\b|" \
              r"(?<!^)(?<![.!?]\s)(?<![\w-])[A-Z][a-zA-Z]{2,}\b"
    link = r'(?:of|de|del|della|des|du|la|le|di|da|von|van|al|el|y|and)'
    # neighbouring names make one term: "Core Ultra 9 285K" is one product, "Core" alone is not it; short
    # linking words stay inside a name ("Copa del Rey")
    for run in re.finditer(r'(?:%s)(?:\s+(?:%s\s+)?(?:%s|\d+))*' % (pattern, link, pattern), text or ''):
        words = [w for w in run.group(0).split() if timed_words.fold(w) not in names]
        while words and words[0].lower() in TITLES:  # "CEO Lip-Bu Tan" is the person Lip-Bu Tan
            words.pop(0)
        while words and words[-1].isdigit():
            words.pop()
        term = ' '.join(words)
        if term and term not in terms and timed_words.fold(term) not in names:
            terms.append(term)
    return terms


# a year after these words is a target or a starting point, not when the line happens ("by 2030", "since 1974")
NOT_WHEN = (r"(?:by|until|till|before|through|towards?|target(?:ed|s)?|goal|plan(?:ned|s)? for|aims? for|"
            r"deadline|horizon|vision|since|from|d'ici|jusqu'en|jusqu'à|avant|à l'horizon|horizon|depuis|"
            r"bis|seit|para|hasta|desde|entro|بحلول|حتى|قبل|منذ|رؤية)\s+(?:(?:the )?(?:end of |year |l'an |l'année |عام |سنة ))?$")


def line_years(line, today=None):
    """The years a line is set in: not the future ("by 2030" is a target) and not a year after a target or
    since-word ("since 1974" starts a span)."""
    this_year = (today or datetime.date.today()).year
    found = set()
    for match in re.finditer(r'\b(?:19|20)\d{2}\b', line or ''):
        year = int(match.group(0))
        if year > this_year or re.search(NOT_WHEN, line[max(0, match.start() - 30):match.start()], re.I):
            continue
        found.add(match.group(0))
    return found


def check_line(line, assets, entities, want='specific'):
    """Problems of one script line's assets: [(severity, text)]. assets: [(name, record with 'verdicts'
    {entity: judge() result}, optional 'date' and 'older': the older_than_story of search_by_picture)]."""
    problems = []
    about = line_entities(line, entities)
    for name, record in assets:
        verdicts = record.get('verdicts') or {}
        if not verdicts:
            problems.append(('check', '%s: not checked yet (check_assets)' % name))
            continue
        for entity in about:
            verdict = verdicts.get(entity['name'])
            if verdict is None:
                problems.append(('check', '%s: not checked for %s (check_assets with entity=%r)'
                                 % (name, entity['name'], entity['name'])))
                continue
            if verdict['shows'] is False:
                problems.append(('wrong', '%s does not show %s (%s)' % (name, entity['name'], '; '.join(verdict['reasons']))))
            elif verdict['shows'] is None:
                problems.append(('unsure', '%s: unsure it shows %s (%s) - look at it and record the answer with '
                                 'tag_asset' % (name, entity['name'], '; '.join(verdict['reasons']))))
            elif asset_evidence.level_rank(verdict['specificity']) > asset_evidence.level_rank(want):
                problems.append(('weak', '%s is only %s for %s (%s); the project wants %s or better'
                                 % (name, verdict['specificity'], entity['name'], '; '.join(verdict['reasons'][:2]), want)))
        if not about:
            # a line about no listed entity: a generic picture is fine, unless the line is a specific claim
            levels = [v['specificity'] for v in verdicts.values()]
            if levels and all(l == 'generic' for l in levels) and distinctive_terms(line, entities):
                problems.append(('weak', '%s is generic under a specific line' % name))
        now = NOW_WORDS.search(line or '')
        if record.get('older') and now:
            problems.append(('date', '%s is an OLDER PICTURE (seen %d days before the story); the line says "%s"'
                             % (name, record['older']['days'], now.group(0))))
        years = line_years(line)
        when = record.get('date')
        if years and when and when[:4] not in years and all(abs(int(when[:4]) - int(y)) > 1 for y in years):
            problems.append(('date', '%s is from %s; the line is about %s' % (name, when, ', '.join(sorted(years)))))
    return problems
