"""What each line of a script needs, has and gets wrong, as data: coverage, check_script and
source_pack say the same things from here."""

import re
from types import SimpleNamespace

from mcp.server.mcpserver.exceptions import ToolError

from cuttings.mcp_server import asset_checks, claim_sources, footage_search, pacing, profiles, state
from cuttings.media import shapes, timed_words
from cuttings.research import asset_evidence, claim_checks, line_evidence, story_angles, story_coverage, story_footage


def items_of(lines, script):
    if not lines and not script:
        raise ToolError('Give lines=[{"text": ..., "assets": [...]}] or script="..." (one line per line).')
    return lines or [{'text': t} for t in (script or '').splitlines() if t.strip()]


def context(subject=None):
    """What every line is judged with: the profile's entities, the main one (subject, else the profile's
    only one), what the profile wants, the typed claims and the files with their checks."""
    settings = profiles.read_profile()
    return SimpleNamespace(
        subject=subject, entities=profiles.project_entities(),
        main=profiles.project_entities(subject)[0] if subject else footage_search.main_entity(),
        settings=settings, want=settings.get('want', 'specific'), known=claim_sources.all_claims(),
        entries=asset_checks.fresh([e for e in state.session.manifest()
                                    if e.get('type') in asset_checks.CHECKED_TYPES and e.get('file')]),
        tall=profiles.shapes_wanted(settings)[0] if profiles.tall_project(settings) else None)


def said_about(item, text, ctx):
    """(the listed entities a line names, what it is about when it does not say: its own "about", else the
    subject given)."""
    named = line_evidence.line_entities(text, ctx.entities)
    about = item.get('about') if item.get('about') is not None or not ctx.subject or named else ctx.main['name']
    return named, about


def coverage_row(number, item, ctx, used):
    """One line's coverage: story_coverage.coverage_line's result with 'number', 'text', 'names' (what it is
    about, in words) and 'fills' (how many assigned files fill a tall frame; None when the cut is not tall)."""
    text = str(item.get('text') or '').strip()
    need = pacing.line_shots(item, ctx.settings)
    named, about = said_about(item, text, ctx)
    result = story_coverage.coverage_line(text, ctx.entities, ctx.main, ctx.entries, ctx.known, ctx.want, used, need, about)
    names = ', '.join(e['name'] for e in result['needs']['entities']) or 'none listed'
    if ctx.main is not None and item.get('about') is None and not named and result['needs']['entities']:
        names += (' (subject=%s)' % ctx.main['name'] if ctx.subject else
                  ' (by default: the project\'s; say "about" if not)')
    fills = None
    if ctx.tall and result['assigned']:
        # how many of the line's pictures fill the tall frame; the others are shown whole, small
        by_name = {e.get('id') or e['file']: e for e in ctx.entries}
        fills = sum(1 for name in result['assigned'] if shapes.fills(by_name.get(name) or {}, ctx.tall))
    return dict(result, number=number, text=text, names=names, fills=fills)


def line_subjects(item, text, ctx):
    """(the entities a line is about, the line with them named when it does not name them)."""
    named, about = said_about(item, text, ctx)
    subjects = story_coverage.line_subject(text, ctx.entities, ctx.main, about)
    return subjects, text if named or not subjects else '%s %s' % (' '.join(e['name'] for e in subjects), text)


def asset_problems(ref, entry, about_text, subjects, ctx):
    """[(severity, message)] of one file under a line (line_evidence.check_line)."""
    ev = entry.get('evidence') or {}
    record = {'verdicts': ev.get('verdicts'), 'date': ev.get('date'),
              'older': (entry.get('picture_search') or {}).get('older_than_story')}
    return line_evidence.check_line(about_text, [(str(ref), record)],
                                    ctx.entities + [e for e in subjects if e not in ctx.entities], ctx.want)


def line_words(text, subjects):
    """The words that say what a line shows besides who it is about, longest first ("desert", "stadium")."""
    names = set(w for s in subjects for n in [s['name']] + list(s.get('aliases') or []) for w in story_angles.match_words(n))
    words = set(story_angles.stem(w) for w in timed_words.fold(text).split() if len(w) >= 4 and not re.search(r'\d', w)
                and w not in story_footage.STOPWORDS and w not in story_angles.CASELESS_STOPWORDS)
    return sorted(words - names, key=lambda w: (-len(w), w))


def in_order(text, words):
    """The words of a line that are line_words, as written and in its order ("chips clean rooms")."""
    out = [w for w in re.findall(r"[\w'-]+", text) if any(story_angles.stem(f) in words for f in timed_words.fold(w).split())]
    return list(dict.fromkeys(out))


def matched(record, words):
    """How many of line_words a file's or a result's caption, or the text in its picture, has (a longer form
    counts: "stadium", "stadiums"; "rooms", "room")."""
    theirs = timed_words.fold('%s %s' % ((record.get('evidence') or {}).get('picture_text') or '',
                                         asset_evidence.metadata_text(dict(record, source_url=record.get('source_url') or
                                                                           record.get('url'))))).split()
    theirs = set(_plain(story_angles.stem(w)) for w in theirs)
    return sum(1 for w in set(_plain(w) for w in words) if w in theirs or (
        len(w) >= 5 and any(t.startswith(w) or (w.startswith(t) and len(t) >= (4 if len(w) - len(t) <= 2 else 5))
                              for t in theirs)))


def _plain(word):
    """A word without the first alef that place names are written with or without (انواكشوط, نواكشوط)."""
    return word[1:] if word.startswith('ا') and len(word) >= 5 else word


def fits_words(record, words):
    return matched(record, words) > 0


def names_a_term(entry, terms):
    """True when a file's caption, or the text in its picture, has one of the line's own names."""
    words = timed_words.fold(((entry.get('evidence') or {}).get('picture_text') or '') + ' ' +
                             asset_evidence.metadata_text(entry))
    return any(timed_words.fold(t) in words for t in terms)


def check_row(number, item, ctx):
    """One line against its assets and the typed claims: {'number', 'text', 'problems': [(severity, message)]}."""
    text = str(item.get('text') or '').strip()
    subjects, about_text = line_subjects(item, text, ctx)
    problems, checked, assets = [], [], []
    for ref in item.get('assets') or []:
        entry = asset_checks.find_entry(ctx.entries, ref)
        if entry is None:
            problems.append(('missing', '%s: not in the manifest' % ref))
            continue
        assets.append((ref, entry))
        checked += asset_problems(ref, entry, about_text, subjects, ctx)
    problems += checked
    terms = line_evidence.distinctive_terms(text, ctx.entities)
    exact = [str(ref) for ref, entry in assets if terms and names_a_term(entry, terms)]
    if exact:
        problems.append(('ok', 'exact: %s name%s %s' % (', '.join(exact), 's' if len(exact) == 1 else '',
                                                      ', '.join(terms[:3]))))
    problems += claim_checks.check_text(text, ctx.known, [e['name'] for e in subjects])
    return {'number': number, 'text': text, 'problems': problems}
