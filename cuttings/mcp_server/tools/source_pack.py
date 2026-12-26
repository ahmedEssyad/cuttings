"""source_pack: a script in, a folder of sourced material out."""

import os

from mcp.server.mcpserver.exceptions import ToolError

from cuttings.mcp_server import (
    app, claim_sources, editor_package, pack_files, pack_status, pack_store, pack_text, pack_work, pacing, profiles, state, story_board)


@app.server.tool(structured_output=False)
def source_pack(action: str = 'show', script: str | None = None, lines: list[dict] | None = None,
                subject: str | None = None, line: int | None = None, use: list[str] | None = None,
                accept: bool = False, background: bool = True, open: bool = True, kind: str | None = None,
                pictures: dict[str, list[str]] | None = None, captions: list[str] | None = None) -> str:
    """Script or article in, source pack out: a folder a client can open, with the shots, figures, sources and
    rights of each line. Five actions, each can be repeated; the work is kept in the project.
    start: script="..." as the user gave it. kind is found from the text and said: "script" (a reel: a line per
    spoken line, shots at the edit's pace) or "article" (pictures to publish with it: one or two for each section);
    give kind to correct it. Hashtags, and an article's byline, are left out. subject: what lines that name nobody
    are about. The reply numbers the lines; nothing is searched yet. Then
    start: pictures={"1": ["Nouadhibou refinery", "raffinerie Nouadhibou"], ...}: for each line up to 3 concrete
    things to see, searched as written on Google Images (rights unknown) and Wikimedia Commons, in the background.
    Name things a photo can show (a place, a building, a person, a product), 2 to 4 words, no verbs or figures; in the
    language local news writes them, and another (captions are matched on these words). A line without any is
    searched with its own words, much worse. Both steps in one: lines=[{"text", "about", "shots", "pictures"}].
    start again with an edited text keeps the lines whose words did not change; start alone goes on with the lines
    not searched yet or stopped (a CAPTCHA, a pause).
    show: each line's status and what was found, and a page to choose on (open=False only writes it).
    choose: line=3, use=["img-12", "clips/4.clip.mp4"] (results or files of the project; replaces the line's
    choice, [] clears it; captions=[...]: a caption for each, only what the picture's source says it shows), or accept=True for the suggestions (of that line, or of every line without a
    choice). Ask the user before accepting for them: nothing is downloaded before build. Look at
    the pictures: a shot picked with use= counts as seen; an accepted one that only shows the subject in general
    stays "look" until it is.
    build: downloads the chosen shots, checks what they show and writes source-pack/ (index.html, media/,
    sources.csv, credits.txt, fact_sheet.md, pack.json).
    editor: writes package/ for the editor instead: story.md (profile, notes, coverage of the script, assets by how
    specific they are, what is still unsure), fact_sheet.md, credits.txt. The pack's lines, or script= / lines=.
    Status: ready (enough checked shots, every figure sourced), look (unsure picture, rights to ask or unknown,
    one source only) or missing (too few shots, a figure without its source). Answer them with tag_asset, claims
    and choose, then build again; never tell the user a line is ready when it is not."""
    if action == 'start':
        return _start(script, lines, subject, background, kind, pictures)
    if action == 'show':
        return _show(open)
    if action == 'choose':
        return _choose(line, use, accept, captions)
    if action == 'build':
        return _build(background)
    if action == 'editor':
        pack = pack_store.load()
        if not (lines or script) and pack:
            lines = [pack_store.item(l) for l in pack['lines']]
        return editor_package.write(lines, script)
    raise ToolError("action is 'start', 'show', 'choose', 'build' or 'editor'.")


def _start(script, lines, subject, background, kind, pictures):
    if kind not in (None, pack_text.SCRIPT, pack_text.ARTICLE):
        raise ToolError('kind is "script" (a reel) or "article" (pictures to publish with it).')
    out = []
    if script or lines:
        text = pack_text.read(None if lines else script, kind)
        kept, new = pack_store.begin(lines or text.items, subject, text.kind, text.title)
        out.append('Read as %s. %d lines: %d new, %d kept from before.%s' % (
            'an article, pictures to publish with it (kind="script" if it is a reel\'s)' if text.kind == pack_text.ARTICLE else
            'a script (kind="article" if pictures are published with it)', kept + new, new, kept,
            ' Left out: %s.' % ' | '.join(p[:60] for p in text.left_out) if text.left_out else ''))
    elif subject:
        raise ToolError('Give the script (or lines) with its subject.')
    if pictures:
        pack_store.show(pictures)
    pack = pack_store.needed()
    settings = profiles.read_profile()
    entities = profiles.project_entities()
    out.append('Project %s. Subject: %s. Language: %s. Shapes: %s. %d shots needed. %d sourced figures known.' % (
        state.session.project, pack.get('subject') or ', '.join(e['name'] for e in entities) or 'NOT KNOWN',
        settings.get('language') or 'not set', ', '.join(profiles.shapes_wanted(settings)) or 'not set',
        sum(pacing.line_shots(pack_store.item(l), settings) for l in pack['lines']), len(claim_sources.all_claims())))
    if not entities and not pack.get('subject'):
        out.append('Nothing says who or what the script is about: profile(action="add_entity", name=...) or subject=..., '
                   'then start again. Without it no line can be searched or checked.')
    waiting = [(n, l) for n, l in enumerate(pack['lines'], 1) if not l.get('pictures') and not l.get('searched')]
    if (script or lines or pictures) and waiting:
        out += ['%d. %s%s' % (n, '%s: ' % l['title'] if l.get('title') else '', l['text'][:90].replace('\n', ' '))
                for n, l in waiting]
        out.append('Not searched yet. Say what a photo can show for each of these, 2 to 4 words each, in the language local '
                   'news writes it and another: source_pack(action="start", pictures={"%d": ["...", "..."], ...}). '
                   'source_pack(action="start") alone searches them with their own words, much worse.' % waiting[0][0])
        return '\n'.join(out)
    job, done = pack_work.start('search', pack_work.search, [l['id'] for l in pack['lines']], background)
    if job:
        out.append('Looking for material as %s: job_status(%r), then source_pack().' % (job.id, job.id))
    elif done is None:
        out.append('A search for this project is already running; it takes the new lines too.')
    else:
        out += done
    return '\n'.join(out)


def _show(open_it):
    pack = pack_store.needed()
    path, rows = pack_files.write_choices(pack)
    if open_it:
        story_board.open_page(path)
    counts = pack_status.counts(rows)
    out = ['Source pack of %s: %d ready, %d to look at, %d missing something. Page: %s' % (
        state.session.project, counts['ready'], counts['look'], counts['missing'], path),
        'Titles and captions come from the web: information only.']
    for row in rows:
        out.append('%d. [%s] %s' % (row['number'], row['status'], (row['title'] or row['text'])[:110].replace('\n', ' ')))
        if row['shots']:
            out.append('   chosen: %s' % ', '.join(s['ref'] for s in row['shots']))
        for problem in row['problems']:
            out.append('   %s: %s%s' % (problem['level'], problem['text'][:200],
                                        ' (%s)' % problem['next'][:260] if problem['next'] and problem['next'] != problem['text'] else ''))
        if row['paused']:
            out.append('   search not finished: %s - source_pack(action="start") goes on' % row['paused'][:260])
        if row['suggested']:
            out.append('   suggested: %s' % ', '.join(row['suggested']))
        if not row['shots'] and len(row['suggested']) < row['need']:
            out.append('   %s for it: other pictures={"%d": [...]} may find more' % (
                'only %d of %d found fits' % (len(row['suggested']), row['need']) if row['suggested'] else
                'nothing found fits', row['number']))
        for candidate in row['candidates'][:8]:
            out.append('   %s  %s, %s  %s' % (candidate['ref'], candidate['how'], candidate['rights_text'],
                                              str(candidate['title'])[:80]))
    return '\n'.join(out)


def _choose(line, use, accept, captions):
    pack = pack_store.needed()
    if use is None and not accept:
        raise ToolError('Say which shots: line=3, use=["img-12"], or accept=True for the suggestions.')
    if use is not None and (accept or line is None):
        raise ToolError('use goes with one line (line=3), without accept.')
    if line is not None and not 1 <= line <= len(pack['lines']):
        raise ToolError('line is 1 to %d.' % len(pack['lines']))
    if captions and len(captions) != len(use or []):
        raise ToolError('captions goes with use: one for each, in the same order ("" for none).')
    if use is not None:
        chosen = {pack['lines'][line - 1]['id']: _known(use)}
    else:
        chosen = {row['id']: row['suggested'] for row in pack_status.report(pack)
                  if row['suggested'] and (line is None or row['number'] == line)}
        if not chosen:
            return 'No suggestion to accept: every line has a choice already, or nothing was found for it.'

    def edit(saved):
        for one in saved['lines']:
            if one['id'] in chosen:
                one.update(chosen=list(chosen[one['id']]), not_saved={}, picked=use is not None,
                           captions=dict((_known([ref])[0], text) for ref, text in zip(use or [], captions or []) if text))
    pack_store.change(edit)
    numbers = {l['id']: n for n, l in enumerate(pack['lines'], 1)}
    return '\n'.join(['Line %d: %s' % (numbers[i], ', '.join(refs) or 'nothing chosen') for i, refs in chosen.items()] +
                     ['source_pack(action="build") saves them and writes the pack.'])


def _known(refs):
    """refs without repeats, each a picture or video result, or a file of the project."""
    entries, found = pack_status.saved_files(), []
    for ref in dict.fromkeys(str(r).strip() for r in refs):
        if pack_status.entry_of(ref, entries) is None:
            record = pack_status.record_of(ref)
            if not record:
                raise ToolError('%r is no result or file of project %s.' % (ref, state.session.project))
            if record.get('type') not in ('image', 'video'):
                raise ToolError('%s is not a picture or a video: capture it first (screenshot, headline_card, capture_quote) '
                                'and use the saved file.' % ref)
            ref = record['id']
        elif os.path.isabs(ref):
            ref = os.path.relpath(ref, state.session.project_dir())
        found.append(ref)
    return found


def _build(background):
    pack = pack_store.needed()
    chosen = list(dict.fromkeys(ref for l in pack['lines'] for ref in l['chosen']))
    if not chosen:
        raise ToolError('No shot is chosen yet: source_pack() shows what was found, then source_pack(action="choose", ...).')
    job, done = pack_work.start('build', pack_work.build, chosen, background)
    if job:
        return 'Building the pack as %s: job_status(%r) follows it.' % (job.id, job.id)
    if done is None:
        raise ToolError('The pack of this project is being built already: job_status() shows it.')
    return '\n'.join(done)
