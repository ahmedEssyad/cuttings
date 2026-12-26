"""download, and the size a video is fetched at."""

from mcp.server.mcpserver.exceptions import ToolError

from cuttings.mcp_server import app, config, imaging, jobs, profiles, state, video_captions
from cuttings.mcp_server.saving import batch, file_names, video_limits
from cuttings.media import framing, sizes


def _download_job(job, max_height, max_size_mb, include_flagged=False, max_px=None, page='videos', part=None, name=None):
    also = {} if page == 'videos' else {'page': page}       # only when asked: the usual call stays as it was
    also.update({'part': part} if part else {})
    also.update({'name': name} if name else {})
    lines = batch.download_items(job.ids, max_height, max_size_mb, job, include_flagged, max_px, **also)
    return lines + ['Into project %s: %s' % (job.project, state.session.project_dir(None, job.project))]


def project_line():
    """Which project a download goes into, and a warning when it was not chosen in this session: a reconnect
    starts in the project used last, so a link for a new story would land in yesterday's folder."""
    explicit = getattr(state.current_call, 'project', None)
    line = 'Project: %s (%s)' % (state.session.project, state.session.project_dir())
    if not explicit and state.session.project_source != 'chosen with set_project':
        line += (' - NOT chosen in this session (%s). If this is for another story, set_project(...) first or '
                 'pass project=..., and forget() what landed here.' % state.session.project_source)
    return line


@app.server.tool(structured_output=False)
def download(ids: list[str], max_height: int | None = None, max_size_mb: int = config.MAX_VIDEO_MB, background: bool = False,
             include_flagged: bool = False, max_px: int | None = None, page: str = 'videos',
             start: str | float | None = None, end: str | float | None = None, said: str | None = None,
             name: str | None = None) -> str:
    """Save results into the project folder (images/, videos/) and record each in manifest.json with
    its source, site, title and license hint. ids: from search_images (img-...) or search_videos (vid-...),
    of this run or an earlier one (results are kept in the project, so yesterday's ids still work), or the
    address of a result (its picture, its page or its video) - also an address no search gave: a picture's
    address, a video's page, or any page (the videos it holds are found in its code and each is saved;
    page='pictures' saves its pictures instead, page='documents' its PDF, Markdown, text and office files
    (into documents/), page='all' the three; a site's home address stands for the site). A document's own
    address works too. A Facebook post's, album's or photo's address (signed in: sign_in("facebook")) gives
    every photo of the post or album at full size, in its order - about 2 s a photo, so background=True for
    an album.
    max_height: video resolution on the shorter side (360, 720, 1080, 1440, 2160). Default: what the edit
    needs - from the profile's edit_size (profile set edit_size="1920x1200", or the first cut_clip target),
    with room for cropping (a 1920x1200 or 9:16 edit -> 2160, 1920x1080 -> 1440); 1080 without one.
    The site's largest is taken when it has less. A few seconds of a long video, without the whole file:
    said='words spoken in it' (one video, not downloaded yet) finds the words in the captions on its site and
    saves just that moment with 3 s around it; or start, end (seconds, 'm:ss' or 'h:mm:ss') for a part you
    know. Parts are at full quality, not re-encoded; the file's times start at 0 and the manifest entry's
    'part' says where that is in the video. max_size_mb (default 2000): the size is known before anything
    is fetched; a video over it is saved at the largest smaller size that fits, and the reply says so
    (refused only when no size fits). Videos need yt-dlp and can take
    minutes: use background=True to get
    a job id at once, then job_status to follow it and cancel_job to stop it. Results that mention someone
    on the project's do-not-show list are skipped; include_flagged=True saves them (only after the user
    has looked and agreed). max_px (e.g. 2400): also save a video-ready copy of each picture next to the
    original - longest side at most max_px, upright, RGB JPEG (PNG when transparent); the original is kept
    for credits and other sizes, and the manifest records both. Pass all the ids in one call: pictures
    are fetched 8 at a time and videos 4 at a time (CUTTINGS_PARALLEL_VIDEOS), and files are still numbered in
    the order of the ids. name (e.g. 'src'): a short file name for what is saved - videos/src.mp4, then
    src-2, src-3... in the order of the ids (letters, digits, '-', '_' only: easy in a shell); files already
    in the project keep their names."""
    if page not in ('videos', 'pictures', 'documents', 'all'):
        raise ToolError("page must be 'videos', 'pictures', 'documents' or 'all'.")
    if max_px is not None:
        if not imaging.MIN_VIDEO_PX <= int(max_px) <= imaging.MAX_VIDEO_PX:
            raise ToolError('max_px must be between %d and %d (e.g. 2400 for a 4K edit, 1920 for 1080p).'
                            % (imaging.MIN_VIDEO_PX, imaging.MAX_VIDEO_PX))
        max_px = int(max_px)
    if name is not None:
        name = file_names.safe(name)
    try:
        part = video_limits.part_of(start, end)
    except ValueError as e:
        raise ToolError('%s. start and end are times in the video: seconds, or m:ss.' % e)
    found = []
    if said:
        if part:
            raise ToolError('Give said (the words spoken) or start and end, not both.')
        part, line = video_captions.part_said(ids, said)
        found = [line]
    max_height, why = _wanted_height(max_height)
    videos = page in ('videos', 'all') and any(not str(i).startswith(('img-', 'news-', 'doc-')) for i in ids or [])
    note = found + (['Videos at up to %dp%s.' % (max_height, why)] if videos and why else [])
    if background:
        job = jobs.start_job(ids, _download_job, max_height, max_size_mb, include_flagged, max_px,
                             *((page, part, name) if name else (page, part) if part else () if page == 'videos' else (page,)))
        app.data('download', job=job.id, project=state.session.project)
        return '\n'.join(['Started %s for %d item(s) in the background. Call job_status(%r) to follow it.'
                          % (job.id, len(job.ids), job.id), project_line()] + note)
    asked = list(ids or [])
    lines = batch.download_items(asked, max_height, max_size_mb, include_flagged=include_flagged, max_px=max_px,
                                 page=page, part=part, **({'name': name} if name else {}))
    items = []
    for item in asked:                       # as data: each item's saved file, or why not
        try:
            record = state.session.result(item) or {}
        except ToolError:
            record = {}
        name = record.get('id') or item
        line = next((l[len(name) + 2:] for l in lines if l.startswith('%s: ' % name)), None)
        saved = bool(line and line.startswith('saved'))
        items.append(dict({'id': name, 'asked': item if item != name else None, 'file': record.get('file'),
                           'saved': saved, 'note': line}, **({} if saved else jobs.why_not(record))))
    app.data('download', project=state.session.project, items=items)
    return '\n'.join([project_line()] + note + lines)


DEFAULT_VIDEO_HEIGHT = 1080


def same_shape(aspect, size):
    """The aspect ('16:10') is the shape of the edit size ('1920x1200')."""
    try:
        ratio, edit = framing.parse_aspect(aspect), sizes.parse_size(size)
    except ValueError:
        return False
    return bool(ratio) and abs(ratio[0] / ratio[1] - edit[0] / float(edit[1])) < 0.01


def _wanted_height(max_height):
    """(height, why) for a download: the one asked for, else what the profile's edit size needs."""
    if max_height:
        height = int(max_height)
        if not 144 <= height <= 4320:
            raise ToolError('max_height is the shorter side in pixels, e.g. 720, 1080, 1440 or 2160.')
        return height, ''
    size = profiles.read_profile().get('edit_size')
    if size:
        try:
            edit = sizes.parse_size(size)
            return sizes.source_height_for(edit), (
                ': the edit is %dx%d (profile edit_size) and clips are cropped (avoid_text, reframing), so they are '
                'cut from a larger picture - max_height=1080 for smaller files' % edit)
        except ValueError:
            pass
    return DEFAULT_VIDEO_HEIGHT, (' (no edit size in the profile: profile set edit_size="1920x1200" makes downloads '
                                  'large enough for that edit)')
