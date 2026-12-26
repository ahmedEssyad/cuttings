"""The text a source pack is made from: a script read line by line (a reel), or an article read section by
section, whose pictures are published with it. No network, no project."""

import re
from types import SimpleNamespace

SCRIPT, ARTICLE = 'script', 'article'
ARTICLE_WORDS, PARAGRAPH_WORDS = 150, 20      # an article: at least so many words, in paragraphs of about this length
HEADING_WORDS = 12                            # a heading has no more
TITLE_WORDS = 4                               # before the text: a title has at least so many, a byline fewer
SECTION_WORDS = 130                           # an article without headings is cut in parts of about this length
SECOND_PICTURE = 80                           # words from which a section takes two pictures
ENDS = re.compile(r'[.!…;؛:,،]["»”)\]]*$')
TAGS = re.compile(r'^(?:[#@][\w-]+[\s,،]*)+$|^https?://\S+$')


def _words(text):
    return len(text.split())


def kind_of(paragraphs):
    """'article' for paragraphs of running text, 'script' for short spoken lines."""
    body = sorted(_words(p) for p in paragraphs if _words(p) > HEADING_WORDS)
    long = body and body[len(body) // 2] >= PARAGRAPH_WORDS and len(body) >= 3
    return ARTICLE if long and sum(_words(p) for p in paragraphs) >= ARTICLE_WORDS else SCRIPT


def read(text, kind=None):
    """What the text holds: 'kind', 'title' (an article's, or None), 'items' (lines as the pack takes them:
    'text', and for an article 'title', 'shots') and 'left_out' (hashtags, addresses, a byline)."""
    paragraphs = [' '.join(p.split()) for p in (text or '').splitlines() if p.strip()]
    left_out = [p for p in paragraphs if TAGS.match(p)]
    paragraphs = [p for p in paragraphs if not TAGS.match(p)]
    kind = kind or kind_of(paragraphs)
    if kind != ARTICLE:
        return SimpleNamespace(kind=kind, title=None, items=[{'text': p} for p in paragraphs], left_out=left_out)
    title, sections, more = _sections(paragraphs)
    items = []
    for heading, body in sections:
        words = sum(_words(p) for p in body)
        items.append({'text': '\n'.join(body), 'title': heading, 'shots': 2 if words >= SECOND_PICTURE else 1})
    return SimpleNamespace(kind=kind, title=title, items=items, left_out=more + left_out)


def _heading(paragraph):
    return paragraph.startswith('#') or (_words(paragraph) <= HEADING_WORDS and not ENDS.search(paragraph))


def _sections(paragraphs):
    """(title, [(heading or None, paragraphs)], what is neither)."""
    first = next((i for i, p in enumerate(paragraphs) if not _heading(p)), len(paragraphs))
    front, heading = [p.lstrip('# ') for p in paragraphs[:first]], None
    title = next((p for p in front if _words(p) >= TITLE_WORDS), None)
    if front and paragraphs[first - 1].startswith('#') and front[-1] != title:
        heading = front.pop()               # marked as a heading right above the text: the first section's
    left_out = [p for p in front if p != title]
    sections, body = [], []
    for paragraph in paragraphs[first:]:
        if _heading(paragraph):
            if body:
                sections.append((heading, body))
            elif heading:
                left_out.append(heading)
            heading, body = paragraph.lstrip('# '), []
        else:
            body.append(paragraph)
    if body:
        sections.append((heading, body))
    elif heading:
        left_out.append(heading)            # a short last line with nothing under it: a signature
    if not any(h for h, _ in sections):
        sections = [(None, part) for _, body in sections for part in _parts(body)]
    return title, sections, left_out


def _parts(body):
    """The paragraphs of an article without headings, in parts of about SECTION_WORDS."""
    parts = [[]]
    for paragraph in body:
        if parts[-1] and sum(_words(p) for p in parts[-1]) + _words(paragraph) > SECTION_WORDS:
            parts.append([])
        parts[-1].append(paragraph)
    return parts
