"""Stories, angles and the fact sheet."""

import re

from cuttings.media import timed_words
from cuttings.research import claim_checks, claim_words, story_footage


# ------------------------------------------------------------------ stories in the news
def key_words(title):
    """The words that say what a headline is about: names (capitalised), numbers, long words."""
    words = set()
    for token in re.findall(r"[\w$%€£.,'-]+", title or ''):
        token = token.strip(".,'-")
        folded = timed_words.fold(token)
        if not folded or folded in story_footage.STOPWORDS:
            continue
        # a script without capitals (Arabic): its names cannot stand out by case, so shorter words count
        caseless = token[:1].isalpha() and token[:1].lower() == token[:1].upper()
        if caseless and (len(folded) < 4 or folded in CASELESS_STOPWORDS):
            continue
        if re.search(r'\d', token) or token[:1].isupper() or len(folded) >= 6 or caseless:
            words.add(folded)
    return words


# common Arabic words of four letters or more that say nothing of what a headline is about
CASELESS_STOPWORDS = set(timed_words.fold(w) for w in '''الذي التي الذين اللذين هذا هذه ذلك تلك هناك هؤلاء بين خلال عند
حتى كانت كان يكون تكون وقال قال قالت أكثر اكثر بعض جميع ضمن منذ لدى حيث عبر بعد قبل أمام امام إلى الى على حول وفي
عن مع إنه انه أنها انها لماذا كيف ماذا عندما بشأن جديد جديدة'''.split())


# Arabic articles and prepositions glued to a word: the same word with or without them is one word
ARABIC_PREFIXES = tuple(timed_words.fold(p) for p in ('وال', 'بال', 'كال', 'فال', 'لل', 'ال'))
COMMON_SHARE = 0.25     # a word in more headlines than this share of a search's results says only what was searched


def stem(word):
    """A key word as headlines are matched: an Arabic word without its glued article or preposition."""
    for prefix in ARABIC_PREFIXES:
        if word.startswith(prefix) and len(word) - len(prefix) >= 3:
            return word[len(prefix):]
    return word


def match_words(title):
    return set(stem(word) for word in key_words(title))


def group_stories(records, threshold=0.25, topic=None):
    """[{'title', 'records', 'outlets', 'newest', 'words'}]: headlines about the same event together (shared key
    words), the most covered first. The words of the topic searched, and words in many of the headlines, say
    only what was searched ("AI" in every result of an AI search): they never join two headlines. A headline
    joins a group only when it is close to at least half of its headlines (no chains: A like B, B like C)."""
    ignore = match_words(topic) if topic else set()
    sets = [match_words(record.get('title')) - ignore for record in records]
    if len(records) >= 8:
        counts = {}
        for words in sets:
            for word in words:
                counts[word] = counts.get(word, 0) + 1
        common = set(word for word, count in counts.items() if count > max(2, COMMON_SHARE * len(records)))
        sets = [words - common for words in sets]
    groups = []
    for record, words in zip(records, sets):
        best, best_score = None, 0.0
        for group in groups:
            shared = [len(words & theirs) for theirs in group['members']]
            if sum(1 for n in shared if n >= 2) * 2 <= len(shared):     # more than half of them
                continue
            score = max(n / float(max(1, min(len(words), len(theirs))))
                        for n, theirs in zip(shared, group['members']) if n >= 2) if max(shared) >= 2 else 0.0
            if score > best_score:
                best, best_score = group, score
        if best is not None and best_score >= threshold:
            best['records'].append(record)
            best['members'].append(words)
            best['words'] |= words
        else:
            groups.append({'records': [record], 'words': set(words), 'members': [words]})
    for group in groups:
        del group['members']
        group['outlets'] = sorted(set(r.get('source') or r.get('site') or '' for r in group['records']) - {''})
        group['title'] = group['records'][0].get('title')
        group['newest'] = max((r.get('published') or '' for r in group['records']), default='')
        group['first'] = min((r.get('published') for r in group['records'] if r.get('published')), default='')
    return sorted(groups, key=lambda g: (len(g['outlets']), len(g['records']), g['newest']), reverse=True)


def story_query(group, most=6):
    """Search words for a story: the words of its first headline that most of its headlines share (in the
    headline's order), else that headline."""
    titles = [r.get('title') or '' for r in group['records']]
    counts = {}
    for title in titles:
        for word in key_words(title):
            counts[word] = counts.get(word, 0) + 1
    need = max(2, (len(titles) + 1) // 2) if len(titles) > 1 else 1
    chosen = []
    for token in re.findall(r"[\w$%€£.,'-]+", titles[0]):
        folded = timed_words.fold(token.strip(".,'-"))
        if counts.get(folded, 0) >= need and folded not in [timed_words.fold(c) for c in chosen]:
            chosen.append(token.strip(".,'-"))
    return ' '.join(chosen[:most]) if len(chosen) >= 2 else titles[0]


# ------------------------------------------------------------------ how others told it
ANGLES = [('question', r'\?|^(why|how|what|is|can|should|pourquoi|comment|لماذا|كيف|هل)\b'),
          ('number', r'\d'), ('superlative', r'\bworst|\bbest|\bbiggest|\blargest|\brecord|\bhistor|\bever\b|أكبر|أسوأ'),
          ('explainer', r'\bexplain|\bwhy\b|\bhow\b|\bwhat happened|\bpourquoi|\bexpliqu|لماذا|كيف|شرح'),
          ('reaction', story_footage.REACTION_WORDS), ('warning', r'\bwarn|\bcrash|\bcollapse|\bdanger|\bpanic|تحذير|انهيار'),
          ('person', story_footage.PEOPLE_WORDS)]


def angles(titles):
    """[(angle, count)] across titles, most used first, and the most common words."""
    counts = {}
    for title in titles:
        for name, pattern in ANGLES:
            if re.search(pattern, title or '', re.I):
                counts[name] = counts.get(name, 0) + 1
    words = {}
    for title in titles:
        for word in set(w for w in timed_words.fold(title).split() if w not in story_footage.STOPWORDS and len(w) > 3):
            words[word] = words.get(word, 0) + 1
    return sorted(counts.items(), key=lambda kv: -kv[1]), \
        [w for w, n in sorted(words.items(), key=lambda kv: -kv[1]) if n > 1][:12]


# ------------------------------------------------------------------ the fact sheet
def fact_sheet(all_claims):
    """Markdown: facts by entity, each with its exact meaning, as-of time and source; facts given by one
    source only, and the same fact with different values from different sources, pointed out."""
    groups = {}
    for claim in all_claims:
        groups.setdefault(claim.get('entity') or '(no entity)', []).append(claim)
    lines, warnings = [], []
    for entity in sorted(groups):
        lines.append('\n## %s\n' % entity)
        lines.append('| What | Value | As of | Source |')
        lines.append('|---|---|---|---|')
        for claim in groups[entity]:
            what = claim_words.DEFINITIONS.get(claim.get('definition'), claim.get('definition'))
            if claim.get('origin') == 'notes' or claim.get('definition') == 'value':
                what = (claim.get('what') or claim.get('note') or claim.get('metric') or what)[:90]
            lines.append('| %s | %s | %s | %s |' % (what.replace('|', '/'), claim_checks.show(claim), claim.get('as_of') or '?',
                                                   (claim.get('source') or '?').replace('|', '/')[:120]))
            if one_source(claim):
                warnings.append('One source only: %s %s (%s)' % (entity, claim_checks.show(claim), (claim.get('source') or '')[:80]))
    for key, same in disagreements(all_claims):
        warnings.append('Sources differ on %s %s (%s): %s' % (key[0], key[1], key[2], '; '.join(
            '%s from %s' % (claim_checks.show(c), c.get('source')) for c in same)))
    return '\n'.join(lines), warnings


def one_source(claim):
    """True when the claim's source or note says that a single source gives it."""
    return bool(re.search(r'\bonly\b|single source|seule source|مصدر واحد', claim.get('source') or '', re.I) or
                re.search(r'single source|one source|only source|seule source|مصدر واحد', claim.get('note') or '', re.I))


def disagreements(all_claims):
    """[((entity, definition, day), claims)] of the same fact given with different values by its sources."""
    seen, found = {}, []
    for claim in all_claims:
        # notes give one date per line, not per number: only claims with an exact date are compared
        if claim.get('definition') in ('value', None) or claim.get('origin') == 'notes' or \
                not re.match(r'\d{4}-\d{2}-\d{2}', str(claim.get('as_of'))):
            continue
        key = (claim.get('entity'), claim.get('definition'), str(claim.get('as_of'))[:10])
        seen.setdefault(key, []).append(claim)
    for key, same in seen.items():
        values = set(round(float(c['value']), 2) for c in same if isinstance(c.get('value'), (int, float)))
        if len(values) > 1:
            spread = max(values) - min(values)
            if spread > 0.01 * max(abs(v) for v in values):
                found.append((key, same))
    return found
