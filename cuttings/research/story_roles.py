"""Who holds a role, from the entity's own words ("Intel CEO Lip-Bu Tan")."""

import re

from cuttings.research import story_footage


# ------------------------------------------------------------------ who holds a role now, from the entity's own words
ROLE_WORDS = {
    'chief executive officer': r'CEO|Chief Executive(?: Officer)?|PDG|directeur g[ée]n[ée]ral|directrice g[ée]n[ée]rale',
    'chairperson': r'Chair(?:man|woman|person)?|pr[ée]sident(?:e)? du conseil',
    'head coach': r'Head Coach|Manager|Coach|entra[iî]neur',
    'head of government': r'Prime Minister|Premier|Premier ministre|Chancellor',
    'head of state': r'President|King|Queen|Pr[ée]sident(?:e)? de la R[ée]publique',
    'director / manager': r'(?:Managing |Executive |General )?Director|Directeur|Directrice',
}
HEADLINE_WORDS = set('''named name names says said say unveils unveiled announces announced reveals revealed warns warned
defends defended takes took faces faced explains plans wants gets makes sees calls steps joins joined leaves left
outlines outlined delivers welcomes opens speaks talks touts bets doubles slams hits sells buys cuts sets is was has
had will would could to at in on for of with from by after over as and or but out up down new full live exclusive
interview keynote speech video watch annonce dit déclare présente'''.split())
NAME = r"([A-Z][\w'’\-]+(?:\s+[A-Z][\w'’\-.]+){1,3})"


def role_mentions(text, entity, role):
    """Names given this role for the entity in text: "Intel CEO Lip-Bu Tan", "Lip Bu Tan, Intel CEO",
    "Lip-Bu Tan, CEO, Intel Corporation", "our CEO, Lip-Bu Tan". Another organisation's role holder
    ("Founder and CEO of SambaNova") does not count."""
    words = ROLE_WORDS.get(role)
    if not words or not text:
        return []
    owner = '|'.join(re.escape(f) for f in sorted([entity['name']] + list(entity.get('aliases') or []), key=len, reverse=True)
                     if f) or re.escape(entity['name'])
    owner = r'(?:%s)(?:\s+(?:Corporation|Corp\.?|Inc\.?|Group|plc|SA|AG))?' % owner
    patterns = [r"(?i:(?:%s)['’]?s?|our|the company['’]s)\s+(?i:%s)\s*[,:]?\s+%s" % (owner, words, NAME),
                r"%s,\s+(?i:%s)\s+(?i:%s)\b" % (NAME, owner, words),
                r"%s,\s+(?i:%s)\s*(?:,|of|at|for)\s+(?i:%s)\b" % (NAME, words, owner)]
    found = []
    for pattern in patterns:
        for match in re.finditer(pattern, text):
            name = []
            for token in match.group(1).split():  # Title Case headlines: "Lip-Bu Tan Named As Defendant"
                if token.lower().strip('.,') in HEADLINE_WORDS or token.lower() in story_footage.STOPWORDS:
                    break
                name.append(token)
            name = ' '.join(name).strip(' .,')
            if len(name.split()) >= 2 and name not in found:
                found.append(name)
    return found
