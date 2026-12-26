"""Queries for footage of people, groups and reactions, in several languages."""

import re

from cuttings.media import mentions, timed_words


STOPWORDS = set('''a an the of in on at to for from by with and or as is was were be been are its it this that these
those how what why who when where which after over about into than says said will would new just more most le la les
de des du un une et en au aux est sur pour par avec dans qui que el los las y في من على إلى عن مع أن هذا هذه'''.split())
# people on screen and people reacting: words in titles that say so
PEOPLE_WORDS = r'\binterview\w*|\bspeech|\bspeaks?\b|\btalks?\b|\bkeynote|\bpress conference|\bpanel|\bq ?& ?a\b|' \
               r'\bemployees?\b|\bworkers?\b|\bstaff\b|\bcustomers?\b|\bfans?\b|\bpeople\b|\bcrowd|\bprotest|' \
               r'\bshoppers?\b|\bbuyers?\b|\bconsumers?\b|\bresidents?\b|\bvoters?\b|\bpassengers?\b|\bvisitors?\b|' \
               r'\bqueue|\blin(?:e|ed|ing) up\b|\bsupporters?\b|\bhabitants?\b|\bclients?\b|' \
               r'\bentretien|\bdiscours|\bconf[ée]rence de presse|\bsalari[ée]s|\bemploy[ée]s|\bfoule|' \
               r'مقابلة|حوار|كلمة|خطاب|مؤتمر صحفي|موظف|عمال|جمهور|حشود|مواطن'
REACTION_WORDS = r'\breact\w*|\bresponds?\b|\bresponse|\bshock\w*|\bstunned|\bcheer\w*|\bapplau\w*|\bboo\w*|\bpanic|' \
                 r'\bcelebrat\w*|\bangry|\boutrage|\bvox ?pop|\bstreet interview|\bwhat people think|\bon the floor|' \
                 r'\br[ée]action\w*|\br[ée]agi\w*|\bmicro-trottoir|\bcol[eè]re|ردود? فعل|ردة فعل|يتفاعل|تفاعل|صدمة|غضب|احتفال'
REACTION_QUERIES = {
    'en': ['{s} reaction', '{s} people react', '{s} reaction interview', '{s} crowd', '{s} street interviews'],
    'fr': ['{s} réaction', '{s} réactions', '{s} micro-trottoir'],
    'ar': ['ردود فعل {s}', '{s} ردة فعل', '{s} تفاعل الناس'],
}
PEOPLE_QUERIES = {
    'en': ['{p} interview', '{p} speech', '{s} press conference', '{s} employees', '{s} interview'],
    'fr': ['{p} interview', '{s} conférence de presse', '{s} salariés'],
    'ar': ['{p} مقابلة', '{s} مؤتمر صحفي', '{s} موظفين'],
}
# a group of people ("shoppers", "Apple Store customers") rather than a person's name: searched as itself and
# with the subject, never as "<group> interview" (that finds job-interview tutorials)
GROUP_QUERIES = {
    'en': ['{g} {s}', '{g}', '{g} street interview', '{s} {g} reaction'],
    'fr': ['{g} {s}', '{g} micro-trottoir'],
    'ar': ['{g} {s}', '{g} آراء'],
}
# titles that teach or sell something instead of showing people: how-tos, job interviews, courses
NOT_FOOTAGE = r'\bhow to\b|\btips\b|\btutorials?\b|interview questions|questions (?:and|&) answers|\bq ?& ?a session\b|' \
              r'\bmock interview|\bjob interview|\binterview (?:prep|tips|guide)|\bhiring\b|\bcareers?\b|\bresume\b|' \
              r'\bsalary\b|\bhow i got\b|\bcourse\b|\bstudy\b|\bexam\b|\bentretien d.embauche|مقابلة عمل'
NAME_PARTICLES = {'de', 'da', 'del', 'der', 'van', 'von', 'bin', 'ibn', 'al', 'el', 'la', 'le', 'di', 'du', 'dos', 'ben'}


def is_name(text):
    """A person's name ("Tim Cook", "Lip-Bu Tan", "Ursula von der Leyen") rather than a group of people
    ("shoppers", "Apple Store customers"): 2 to 5 words, each written with a capital (particles aside)."""
    words = (text or '').split()
    if not 2 <= len(words) <= 5:
        return False
    return all(w[:1].isupper() or w.lower() in NAME_PARTICLES or not w[:1].isalpha() for w in words) and \
        any(w[:1].isupper() for w in words)


def group_queries(groups, subject, language='en', limit=6):
    """Search phrases for groups of people: each with the subject (when it does not name it already), then
    alone and as street interviews."""
    found = []
    for lang in [language or 'en'] + (['en'] if (language or 'en') != 'en' else []):
        for template in GROUP_QUERIES.get(lang, []):
            for group in groups:
                own = template
                if '{s}' in own and timed_words.fold(subject) in timed_words.fold(group):
                    own = own.replace('{s}', '')   # "Real Madrid fans", not "Real Madrid fans Real Madrid"
                phrase = re.sub(r'\s+', ' ', own.format(g=group, s=subject)).strip()
                if phrase and phrase not in found:
                    found.append(phrase)
    return found[:limit]


GROUP_LINKS = {'in', 'of', 'at', 'from', 'on', 'for', 'du', 'de', 'des', 'à', 'au', 'en', 'في', 'من'}


def group_head(group):
    """The people of a group phrase: "Apple Store customers" -> customers, "flood victims in Valencia" ->
    victims, "supporters du Real Madrid" -> supporters (the word before a linking word, else the last)."""
    words = (group or '').split()
    for i, word in enumerate(words):
        if i and word.lower() in GROUP_LINKS:
            return words[i - 1]
    return words[-1] if words else ''


def off_topic(title):
    """The title says it teaches or sells something (a how-to, job-interview questions): not footage."""
    return bool(re.search(NOT_FOOTAGE, title or '', re.I))


def queries(templates, subject, people=(), language='en', limit=6):
    """Search phrases from templates: {s} the subject, {p} each person (templates without {p} once)."""
    found = []
    for lang in [language or 'en'] + (['en'] if (language or 'en') != 'en' else []):
        for template in templates.get(lang, []):
            names = list(people) if '{p}' in template else [None]
            for person in names:
                if person is None and '{p}' in template:
                    continue
                phrase = template.format(s=subject, p=person or '').strip()
                if phrase not in found:
                    found.append(phrase)
    return found[:limit]


def footage_score(title, pattern, names=()):
    """How well a title says it shows what is wanted: the pattern's words (2 each) and the names (3 each)."""
    text = title or ''
    score = 2 * len(re.findall(pattern, text, re.I))
    folded = mentions.fold_names(text)
    for name in names:
        if mentions.fold_names(name) and mentions.fold_names(name) in folded:
            score += 3
    return score
