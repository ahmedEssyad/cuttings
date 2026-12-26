"""Whether a headline is about a topic (no network): the topic's key words it names, a shared 6-letter stem
counting ("président" names "présidentielle"), the Arabic article or a joined conjunction set aside ("مواد" names
"المواد"). On an outlet's own archive, the words nearly every headline there names (its country: "Mauritanie" on
a Mauritanian site, "Nigeria" on a Nigerian one) are found from the archive itself and count for little."""

import re

from cuttings.research import story_angles

ARABIC_PREFIX = re.compile(r'^(?:وال|بال|فال|كال|لل|ال|و|ب|ف|ل)(?=\w{3})')
COMMON_SHARE = 0.1      # a topic word in more than this share of an outlet's headlines is common there
COMMON_SAMPLE = 50      # headlines needed to say so


def stem(word):
    """A word without the Arabic article or a joined conjunction ("المواد", "والمواد" -> "مواد"), the rest as is."""
    return ARABIC_PREFIX.sub('', word) if word[:1].lower() == word[:1].upper() and word[:1].isalpha() else word


def _same(a, b):
    return a[:6] == b[:6] if min(len(a), len(b)) >= 6 else a == b


def _words(title):
    return set(stem(w) for w in story_angles.key_words(title))


def topic_score(topic_words, title, common=()):
    """How many of the topic's words a headline names, 0 when too few: two (one when the topic has one). Words
    common on the outlet do not make a match: the others must, two of them (one when one is left)."""
    said = _words(title)
    wanted = set(stem(w) for w in topic_words)
    strong = set(w for w in wanted if w not in common)
    named = set(w for w in wanted if any(_same(w, x) for x in said))
    if not wanted or len(named) < min(2, len(wanted)):
        return 0
    if strong != wanted and len(named & strong) < min(2, len(strong)):
        return 0
    return len(named)


def on_topic(topic_words, title):
    """A headline names the topic (topic_score)."""
    return bool(topic_score(topic_words, title))


def common_words(topics, titles):
    """The topics' words named by more than COMMON_SHARE of an outlet's headlines (at least COMMON_SAMPLE)."""
    titles = [t for t in titles if t]
    if len(titles) < COMMON_SAMPLE:
        return set()
    every = [_words(t) for t in titles]
    found = set()
    for word in set(stem(w) for words in topics for w in words):
        if sum(1 for said in every if any(_same(word, x) for x in said)) > COMMON_SHARE * len(every):
            found.add(word)
    return found


def best_score(topics, title, common=()):
    """The best topic_score of a headline over several wordings' key words."""
    return max([topic_score(words, title, common) for words in topics] or [0])
