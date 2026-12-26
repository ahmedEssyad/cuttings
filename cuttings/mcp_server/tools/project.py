"""notes, set_project, session_status."""

import datetime
import time as _time

from mcp.server.mcpserver.exceptions import ToolError

from cuttings.browser import google_lane
from cuttings.mcp_server import (
    accounts_browsers, app, profiles, project_notes, reliability as health_lib, state, transcripts, versions)


@app.server.tool(structured_output=False)
def notes(action: str = 'read', text: str | None = None, section: str | None = None) -> str:
    """The project's notes.md: story angle, numbers checked, open questions - what to remember between
    sessions (session_status shows it on resume). action: 'read'; 'add' (a line under section, e.g.
    section='Numbers checked'; a new section is made if needed); 'replace' (the whole file with text)."""
    action = (action or 'read').strip().lower()
    with state.session.files_lock:
        current = project_notes.read_notes()
        if action == 'read':
            return current or 'No notes yet for project %s: notes("add", "...", section="Story angle").' % state.session.project
        if not text or not text.strip():
            raise ToolError('Give the text.')
        if action == 'replace':
            updated = text.strip() + '\n'
        elif action == 'add':
            if not current:
                current = '# Notes: %s\n\n%s' % (state.session.project, ''.join('## %s\n\n' % name for name in project_notes.NOTES_SECTIONS))
            heading = '## %s' % (section or 'Notes').strip()
            line = '- %s (%s)' % (' '.join(text.split()), datetime.date.today().strftime('%d %b'))
            if heading not in current.split('\n'):
                current = current.rstrip('\n') + '\n\n%s\n\n' % heading
            lines = current.split('\n')
            at = lines.index(heading) + 1
            while at < len(lines) and not lines[at].startswith('## '):
                at += 1
            while at > 0 and not lines[at - 1].strip():
                at -= 1
            lines.insert(at, line)
            updated = '\n'.join(lines)
        else:
            raise ToolError("action must be 'read', 'add' or 'replace'.")
        if len(updated) > project_notes.MAX_NOTES_CHARS:
            raise ToolError('The notes would be over %d characters: tidy them with replace.' % project_notes.MAX_NOTES_CHARS)
        transcripts.write_text(project_notes.notes_path(), updated)
    return updated


# ------------------------------------------------------------------ session
@app.server.tool(structured_output=False)
def set_project(name: str) -> str:
    """Switch to (or create) a project folder; downloads, screenshots and manifest.json go there."""
    clean = state.session.images.sanitize_filename(name)
    if not clean:
        raise ToolError('Give the project a name.')
    with state.session.files_lock:
        state.session.project, state.session.project_source = clean, 'chosen with set_project'
        state.session.remember_project()
    text = 'Project: %s (%d assets in its manifest)' % (state.session.project_dir(), len(state.session.manifest()))
    current = project_notes.read_notes()
    return text + ('\n\nNotes (notes.md):\n' + _short_notes(current) if current else '')


def _short_notes(text, lines=60):
    rows = text.strip().split('\n')
    return '\n'.join(rows[:lines]) + ('\n... (%d more lines: notes())' % (len(rows) - lines) if len(rows) > lines else '')


def _google_browser_text():
    if state.session.google is None:
        return 'searched in the session\'s Chrome (%s)' % state.session.google_note
    running = state.session.google.running()
    if not running:
        return 'the Google browser (one hidden real Chrome for the computer) starts on the next search'
    return 'the Google browser runs (pid %d, %s), used %s' % (
        running['pid'], 'shown' if running.get('pinned') else 'hidden',
        google_lane.ago(_time.time() - (running.get('last_used') or running.get('started') or _time.time())))


@app.server.tool(structured_output=False)
def session_status() -> str:
    """Where things stand: project folder, assets collected, the Chrome window (open, visible, the page
    it shows, and whether Google is showing a CAPTCHA), and the project's notes. Call it when resuming."""
    lines = ['Project: %s (%s)' % (state.session.project_dir(), state.session.project_source),
             'Assets in manifest: %d' % len(state.session.manifest()),
             'Results this session: %d' % len(state.session.results),
             'Browser mode: %s; Chrome %s%s' % (
                 state.session.mode, ('open, ' + ('with a window' if state.session.browser_visible else 'hidden'))
                 if state.session.browser else 'not started',
                 ('; sites shown in the window this session: ' + ', '.join(sorted(state.session.visible_sites)))
                 if state.session.visible_sites else '')]
    lines.append(versions.line())
    if state.session.profile_copy:
        lines.append('Chrome profile: %s (%s)' % (state.session.profile_copy, state.session.profile_note))
    lines.append('Google: %s; %s' % (_google_browser_text(), state.session.lane.summary()))
    lines.append(accounts_browsers.status_line())
    if state.session.health:
        lines.append('Health (%s%s): %s%s' % (state.session.health[0], ', deep' if state.session.health[2] else '',
                                             health_lib.short(state.session.health[1]),
                                             '' if all(r['status'] == 'ok' for r in state.session.health[1])
                                             else ' - health_check gives the reasons'))
    if state.session.orphans_closed:
        lines.append('Closed at start: %d Chrome(s) left behind by an earlier server.' % len(state.session.orphans_closed))
    current_profile = profiles.read_profile()
    if current_profile.get('entities'):
        lines.append('Profile: %s; wants %s evidence' % (', '.join(e['name'] for e in current_profile['entities']),
                                                         current_profile.get('want', 'specific')))
    if state.session.idle_close:
        lines.append('A hidden Chrome closes after %d min without use (closed %d times this session).'
                     % (state.session.idle_close // 60, state.session.idle_closed))
    if state.session.guard is not None:
        lines.append('Traffic guard: on at %s (%d connections, %d refused recently)' % (
            state.session.guard_address, state.session.guard.connections, len(state.session.guard.blocked)))
    elif state.session.guard_note:
        lines.append('Traffic guard: off - ' + state.session.guard_note)
    if state.session.parked is not None and state.session.lock.acquire(timeout=5):
        try:
            waiting = state.session.check_waiting()
            if waiting:
                lines.append(waiting + ' (only %s waits; other sites are read meanwhile)' % state.session.parked['site'])
        finally:
            state.session.lock.release()
    if state.session.browser is not None and state.session.lock.acquire(timeout=5):
        try:
            try:
                lines.append('Page: %s' % state.session.browser.current_url)
                if state.session.captcha_shown():
                    lines.append('CAPTCHA shown by Google in the hidden Chrome: the next Google search opens its '
                                 'window for the user.')
            except Exception:
                lines.append('Chrome is not responding; it will be restarted on the next search.')
        finally:
            state.session.lock.release()
    elif state.session.browser is not None:
        lines.append('Chrome is busy with another task (browser(action="close") resets it if it is stuck).')
    current = project_notes.read_notes()
    lines.append('\nNotes (notes.md):\n' + _short_notes(current) if current else
                 '\nNo project notes yet (notes("add", ..., section="Story angle")).')
    return '\n'.join(lines)
