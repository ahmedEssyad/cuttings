"""search_by_picture: where a picture comes from, when it is known to exist, and larger copies."""
import datetime

from mcp.server.mcpserver.exceptions import ToolError

from cuttings.mcp_server import app, asset_checks, jobs, picture_reports, picture_uploads, state


@app.server.tool(structured_output=False)
def search_by_picture(item: str | list[str] | None = None, story_date: str | None = None, look_up: int = 3,
                      archive: bool = True, include_flagged: bool = False, refresh: bool = False,
                      used: list[str] | None = None, budget: int = 20, upload: bool = False,
                      at: float | None = None) -> str:
    """Search the web for copies of a picture of the project (Google Lens, "Exact matches"), to find where
    it comes from (credits), when it is known to exist (an old picture in a new story) and larger copies.
    item: a picture's id, path or file name in the manifest. By default it must have come from a public
    address (Lens fetches it there: nothing is uploaded). A picture without one - a screenshot, a local file,
    or the frame at=<seconds> of a video or clip - can only be searched by sending Google a copy: ASK THE
    USER about that picture each time, then upload=True for that one call (a JPEG of at most 1600 px without
    the file's metadata is sent; one picture a call, never in a batch). Every result's thumbnail is compared with the picture, so only
    real copies count (the same picture resized, mirrored, cropped, or a larger one ours was cut from).
    Dates are Google's dates of the pages: "seen no later than", never when the photo was taken.
    story_date (YYYY-MM-DD): copies dated at least 30 days earlier mark an OLDER PICTURE (check_assets,
    check_script and credits then use it). Origin: ONE verdict (the subject's own site from the profile, then
    an agency, then the earliest dated copy), likely or possible, with its reasons. A larger copy is only
    called larger after its file was fetched and holds more detail than ours (else "same picture, enlarged");
    it comes with an id for download(), saved next to ours. look_up: how many of the copies named get their
    real address (one Google lookup each, max 5). archive: also when the Wayback Machine first archived the
    earliest copy's page and the picture's own address. Results are kept 30 days (refresh=True searches
    again). Pictures flagged by the do-not-show list are not searched unless include_flagged=True (after the
    user agreed). Two Google pages a search, through the Google lane (about 30 s).
    Many pictures: item=[ids] or "all", and/or used=[ids of the pictures the cut uses] (searched first) run
    as a background job (job_status) within budget new searches, ending with one table: older pictures,
    verified larger copies, origins that differ from the download site, credits to fix."""
    if story_date:
        try:
            datetime.date.fromisoformat(story_date)
        except ValueError:
            raise ToolError('story_date is YYYY-MM-DD.')
    pictures = [e for e in state.session.manifest() if e.get('type') == 'image' and e.get('file')]
    single = isinstance(item, str) and item.strip().lower() != 'all' and not used
    if (upload or at is not None) and not single:
        raise ToolError('upload and at take one picture a call: the user agrees to each picture sent to Google.')
    if single:
        entry = asset_checks.find_entry(pictures, item) or picture_uploads.find(item)
        if entry is None:
            raise ToolError('No picture %r in the manifest of project %s.' % (item, state.session.project))
        if not upload and (at is not None or entry.get('type') != 'image'):
            raise ToolError('%s has no public address to search by. %s.' % (entry['id'], picture_uploads.ASK))
        why = picture_reports.problem(entry, include_flagged, upload)
        if why:
            raise ToolError('%s %s.' % (entry['id'], why))
        if upload:
            entry = picture_uploads.subject(entry, at)
        lines, record = picture_reports.one(entry, story_date, look_up, archive, refresh, upload)
        return '\n'.join(lines + [picture_reports.block(record)])
    if item is None and not used:
        raise ToolError('Give item (an id, a list of ids or "all") or used=[...].')
    chosen, unknown = [], []
    for ref in list(used or []) + (pictures if isinstance(item, str) else list(item or [])):
        entry = ref if isinstance(ref, dict) else asset_checks.find_entry(pictures, ref)
        if entry is None:
            unknown.append(str(ref))
        elif not any(entry is e for e in chosen):
            chosen.append(entry)
    skipped = ['%s %s' % (e['id'], picture_reports.problem(e, include_flagged)) for e in chosen
               if picture_reports.problem(e, include_flagged)] + ['%s: not in the manifest' % u for u in unknown]
    entries = [e for e in chosen if not picture_reports.problem(e, include_flagged)]
    if not entries:
        raise ToolError('No picture to search: %s.' % ('; '.join(skipped) or 'the project has none'))
    job = jobs.start_job([e['id'] for e in entries], picture_reports.many, entries, skipped, story_date, budget, look_up,
                         archive, refresh, what='search_by_picture (%d pictures)' % len(entries))
    return ('Searching %d pictures in the background as %s (at most %d new searches, about 30 s each; pictures '
            'searched in the last 30 days cost nothing): job_status(%r) gives the table.'
            % (len(entries), job.id, max(0, int(budget)), job.id))
