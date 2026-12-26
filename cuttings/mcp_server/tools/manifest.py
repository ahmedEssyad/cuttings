"""forget, refresh_manifest, credits."""

import os
import re

from mcp.server.mcpserver.exceptions import ToolError

from cuttings.mcp_server import (
    app, browsing, clip_tracks, dimensions, failures, formatting, jobs, metadata, safety, state, transcripts)
from cuttings.mcp_server.saving import tracking
from cuttings.media import credit_lines


# ------------------------------------------------------------------ keeping the manifest right
def _wanted_files(items):
    """Real paths and bare file names for items given as paths, file names or result ids."""
    wanted = set()
    for item in items or []:
        item = str(item).strip()
        try:
            record = state.session.result(item)
        except ToolError:
            record = None
        if record and record.get('file'):
            item = record['file']
        wanted.add(os.path.basename(item))
        candidate = item if os.path.isabs(os.path.expanduser(item)) else os.path.join(state.session.project_dir(), item)
        wanted.add(os.path.realpath(os.path.expanduser(candidate)))
    return wanted


def _entry_matches(entry, wanted):
    file = entry.get('file') or ''
    return bool(file) and (os.path.realpath(file) in wanted or os.path.basename(file) in wanted)


@app.server.tool(structured_output=False)
def forget(files: list[str], delete: bool = False) -> str:
    """Remove entries from the project's manifest, so credits no longer list them (e.g. a capture that
    turned out wrong). files: paths, file names or ids (img-..., vid-...). delete=True also deletes the
    files (only files in the projects folder)."""
    wanted = _wanted_files(files)
    removed = []

    def drop(entries):
        kept = []
        for entry in entries:
            (removed if _entry_matches(entry, wanted) else kept).append(entry)
        return kept
    state.session.change_manifest(drop)
    if not removed:
        return 'None of %s is in the manifest of project %s.' % (', '.join(files), state.session.project)
    lines = ['Removed from the manifest:']
    for entry in removed:
        note = ''
        if delete:
            try:
                os.remove(safety.project_file(entry['file']))
                note = ' (file deleted)'
            except (ToolError, OSError):
                note = ' (file not deleted: not found or outside the projects folder)'
        lines.append('- %s %s%s' % (entry.get('type'), entry.get('file'), note))
    return '\n'.join(lines)


def _youtube_licence(meta):
    return meta['license'] or ('standard YouTube licence: the creator keeps the rights - ask permission before reuse'
                               if (meta['platform'] or '').lower() == 'youtube' else None)


def _refresh_job(job, project):
    """Fill in what older versions did not record: videos' channel, full title, date and licence (from
    the video site, without downloading again), pages' date, author and site, every file's size and
    orientation, clips' tracks for framing; remove leftovers of failed downloads."""
    entries, updates = state.session.manifest(project), {}
    key = lambda e: (e.get('file'), e.get('added'))
    videos = [e for e in entries if e.get('type') == 'video' and e.get('source_url')
              and not (e.get('channel') and e.get('published') and e.get('best_resolution')
                       and not (e.get('license_hint') or '').startswith('unknown'))]
    pages = [e for e in entries if e.get('type') in ('screenshot', 'quote', 'headline') and e.get('source_url')
             and not (e.get('published') and e.get('site'))]
    try:
        import yt_dlp
    except ImportError:
        yt_dlp, videos = None, []
        job.lines.append('videos: yt-dlp is not installed, so their details cannot be looked up')
    for number, entry in enumerate(videos, 1):
        if job.cancel.is_set():
            return None
        job.progress = 'video %d of %d: %s' % (number, len(videos), formatting.short(entry.get('title') or entry['source_url'], 60))
        if safety.url_problem(entry['source_url']):
            continue
        try:
            options = {'quiet': True, 'no_warnings': True, 'skip_download': True, 'noplaylist': True,
                       'proxy': state.session.download_proxy() or None}
            with yt_dlp.YoutubeDL(options) as ydl:
                meta = metadata.video_meta(ydl.extract_info(entry['source_url'], download=False))
        except Exception as e:
            job.lines.append('%s: not updated (%s)' % (os.path.basename(entry.get('file') or ''), formatting.short(failures.plain_error(e), 80)))
            continue
        change = dict((k, v) for k, v in meta.items() if v and k not in ('license',))
        if _youtube_licence(meta):
            change['license_hint'] = _youtube_licence(meta)
        updates[key(entry)] = change
        job.lines.append('%s: %s' % (os.path.basename(entry.get('file') or ''), ', '.join(
            '%s %s' % (k, formatting.short(str(v), 50)) for k, v in change.items() if k in ('channel', 'title', 'published'))))
    for number, entry in enumerate(pages[:30], 1):
        if job.cancel.is_set():
            return None
        job.progress = 'page %d of %d: %s' % (number, len(pages), formatting.short(entry['source_url'], 60))
        try:
            with state.session.browser_lock():
                browsing.open_page(entry['source_url'])
                meta = metadata.page_meta(state.session.browser)
        except Exception as e:
            job.lines.append('%s: not updated (%s)' % (os.path.basename(entry.get('file') or ''), formatting.short(failures.plain_error(e), 80)))
            continue
        change = dict((k, v) for k, v in meta.items() if v and not entry.get(k))
        if change:
            updates[key(entry)] = change
            job.lines.append('%s: %s' % (os.path.basename(entry.get('file') or ''), ', '.join(
                '%s %s' % (k, formatting.short(str(v), 40)) for k, v in change.items())))

    def apply(current):
        by_video, sized = {}, 0
        for entry in current:
            entry.update(updates.get(key(entry), {}))
            had = entry.get('orientation')
            sized += bool(dimensions.stamp(entry).get('orientation')) and not had
            if entry.get('type') == 'video' and entry.get('file'):
                by_video[os.path.realpath(entry['file'])] = entry
        if sized:
            job.lines.append('%d files: width, height and orientation recorded' % sized)
        for entry in current:  # clips carry their video's credits
            source = by_video.get(os.path.realpath(entry.get('source_file') or '')) if entry.get('type') == 'clip' else None
            for field in ('channel', 'channel_url', 'title', 'published', 'platform', 'license_hint'):
                if source and source.get(field):
                    entry[field] = source[field]
        return current
    state.session.change_manifest(apply, project)
    _track_clips(job, project)
    folder = state.session.project_dir('videos', project)
    for name in sorted(os.listdir(folder)):
        if re.search(tracking.LEFTOVER, name):
            try:
                os.remove(os.path.join(folder, name))
                job.lines.append('removed a leftover of a failed download: %s' % name)
            except OSError:
                pass
    if not job.lines:
        job.lines.append('Nothing to update: the manifest already has these details.')
    return None


def _track_clips(job, project):
    """Clips cut before tracks existed get theirs: faces and subject every half second, shot changes, bars."""
    clips = [e for e in state.session.manifest(project) if e.get('type') == 'clip' and 'track' not in e
             and e.get('file') and os.path.isfile(e['file'])]
    found = {}
    for number, entry in enumerate(clips, 1):
        if job.cancel.is_set():
            return
        job.progress = 'clip %d of %d: its track for framing' % (number, len(clips))
        try:
            length = max(0.2, float(entry.get('end') or 0) - float(entry.get('start') or 0))
            found[entry['file']] = clip_tracks.measure(entry['file'], length)
        except Exception as e:
            job.lines.append('%s: no track (%s)' % (os.path.basename(entry['file']), formatting.short(failures.plain_error(e), 80)))

    def apply(current):
        for entry in current:
            measured = found.get(entry.get('file'))
            if measured and measured.get('track'):
                entry.update(track=measured['track'], cuts=measured['cuts'])
                if measured.get('inner_picture'):
                    entry['inner_picture'] = measured['inner_picture']
        return current
    if found:
        state.session.change_manifest(apply, project)
        job.lines.append('%d clips: track for framing recorded (faces, subject, shot changes)' % len(found))


@app.server.tool(structured_output=False)
def refresh_manifest() -> str:
    """Bring older manifest entries up to date in the background: videos get their channel, full title,
    upload date and licence from the video site (nothing is downloaded again), pages their publish date,
    author and site, clips their video's credits, every file its width, height and orientation, clips their
    track for framing (faces, subject, shot changes); leftovers of failed downloads are removed. Returns a job
    id: job_status lists what changed."""
    job = jobs.start_job(['manifest'], _refresh_job, state.session.project)
    return 'Updating the manifest of project %s in the background as %s: job_status(%r) lists what changed.' % (
        state.session.project, job.id, job.id)


CREDIT_STYLES = ('txt', 'linkedin', 'tiktok')


@app.server.tool(structured_output=False)
def credits(style: str = 'txt', project: str | None = None, used: list[str] | None = None) -> str:
    """Credits for the sources used in a project (the current one by default), from its manifest: one
    per source, clips crediting the video they come from. style: 'txt' (full: titles, channels or sites,
    dates, links and licence notes, for a video description), 'linkedin' (a Sources list for a post) or
    'tiktok' (names only, at most 150 characters, for a comment). Saved as credits-<style>.txt in the
    project. used: only these files (paths, file names or ids) - the ones that made it into the video.
    A credit is not permission: check the licence notes before publishing."""
    style = (style or 'txt').strip().lower()
    if style not in CREDIT_STYLES:
        raise ToolError('style must be one of %s.' % ', '.join(CREDIT_STYLES))
    name = state.session.images.sanitize_filename(project) if project else state.session.project
    if project and not os.path.isfile(os.path.join(state.session.projects, name, 'manifest.json')):
        raise ToolError('No project %r with a manifest in %s.' % (project, state.session.projects))
    entries = state.session.manifest(name)
    if used:
        wanted = _wanted_files(used)
        entries = [e for e in entries if _entry_matches(e, wanted)]
        if not entries:
            raise ToolError('None of %s is in the manifest of project %s.' % (', '.join(used), name))
    sources = credit_lines.credit_sources(entries)
    if not sources:
        return 'Nothing to credit yet in project %s: download, screenshot, capture_quote or cut_clip first.' % name
    text = credit_lines.credits_text(sources, style)
    path = os.path.join(state.session.project_dir(project=name), 'credits-%s.txt' % style)
    transcripts.write_text(path, text + '\n')
    unclear = [s for s in sources if not s['license'] or 'unknown' in s['license'] or 'ask permission' in s['license']
               or 'check before use' in s['license']]
    footer = ['', '(%d source%s; saved in %s%s)' % (
        len(sources), '' if len(sources) == 1 else 's', path,
        '; %d without a reuse licence - a credit is not permission' % len(unclear) if unclear else '')]
    if style == 'tiktok':
        footer[1] = footer[1][:-1] + '; %d characters)' % len(text)
    return text + '\n'.join(footer)
