"""One download call: pictures and videos in parallel, numbered in the order asked."""

import threading

from mcp.server.mcpserver.exceptions import ToolError

from cuttings.mcp_server import facebook_albums, page_media, privacy, result_store, state
from cuttings.mcp_server.saving import document_files, file_names, picture_files, tracking, video_files
from cuttings.search import facebook_photos, google_links


def _known(item):
    try:
        return state.session.result(item)
    except ToolError:
        return None


def _posts_opened(ids):
    """A post (post-N) in ids is replaced by its pictures and video (changed in place, as _pages_opened)."""
    position = 0
    while position < len(ids):
        record = _known(str(ids[position]))
        media = record.get('media') if record and record.get('type') == 'post' else None
        if record and record.get('type') == 'post' and not media and facebook_photos.kind(record.get('url')):
            media = [record['url']]         # a Facebook post: its address gives every photo (_facebook_opened)
        if media:
            ids[position:position + 1] = list(media)
        position += max(1, len(media or []))


def _facebook_opened(ids):
    """A Facebook post, album or photo address in ids is replaced by every photo (and video) in it, read through
    Facebook's viewer (changed in place, as _pages_opened). Returns (notes, {an address not read: why})."""
    notes, nothing, position = [], {}, 0
    while position < len(ids):
        item, found = str(ids[position]), []
        if facebook_photos.kind(item):        # read again even when kept: what it holds is read only here
            try:
                found, note = facebook_albums.records(item)
            except ToolError as e:
                nothing[item] = facebook_albums.not_read(item, e)
                note = ''
            if found:
                ids[position:position + 1] = [record['id'] for record in found]
                notes.append(note)
        position += max(1, len(found))
    return notes, nothing


def _pages_opened(ids, page='videos', skip=()):
    """Each address in ids that no result has and no video site answers for is read as a page: the videos it
    holds (page='pictures': its pictures; 'documents'; 'all') take its place in ids (changed in place: the caller and the
    job follow the new ids). Returns (notes, {a page that holds none: why})."""
    notes, nothing, position = [], {}, 0
    while position < len(ids):
        item, found, said = str(ids[position]), [], []
        known = _known(item)
        # a news result is an article page: with page= pictures, documents or all, the page's own are what is asked
        article = (known.get('link') or known.get('url')) if known and known.get('type') == 'news' and \
            page in ('pictures', 'documents', 'all') else None
        address = article or item
        if (article or (item.startswith(('http://', 'https://')) and not known)) and item not in skip and \
                not google_links.is_google_link(address):
            for wanted in ('videos', 'pictures', 'documents') if page == 'all' else (page,):
                records, note = page_media.records(address, wanted)
                found += records
                said += [note] if note else []
        if found:
            ids[position:position + 1] = [record['id'] for record in found]
            notes += [note for note in said if ' found (' in note]
        elif said and page in ('pictures', 'documents'):
            nothing[item] = said[0]          # a page without any: not then fetched as if it were a video
        else:
            notes += said
        position += max(1, len(found))
    return notes, nothing


def download_items(ids, max_height, max_size_mb, job=None, include_flagged=False, max_px=None, page='videos',
                   part=None, name=None):
    """Save results into the project; returns one line per id, in the order of ids. Pictures are fetched
    IMAGE_WORKERS at a time and videos _video_workers() at a time, both at once; files still get their
    numbers in the order of ids, without gaps. With a job: reports progress and stops (also during a video) when
    the job is cancelled. Results that mention someone on the do-not-show list are skipped unless
    include_flagged. A page's address is replaced in ids by the ids of the videos (page: or pictures) it holds.
    part (start, end) in seconds: only that part of each video is fetched. name: the files saved are named
    name, name-2... (file_names)."""
    project = job.project if job is not None else state.session.project
    _posts_opened(ids)
    notes, nothing = _facebook_opened(ids)
    more_notes, more_nothing = _pages_opened(ids, page, skip=nothing)
    notes, nothing = notes + more_notes, dict(nothing, **more_nothing)
    lines, pictures, videos, documents, seen = {}, [], [], [], set()
    claims = {'lock': threading.Lock(), 'keys': {}}  # video key -> the first id with it
    for position, item in enumerate(ids):
        if item in nothing:
            lines[position] = [nothing[item]]
            continue
        # one wrong id must not stop the others from being saved
        record = _known(item)
        if not record and str(item).startswith(('http://', 'https://')):
            record, why = result_store.from_address(item)   # an address no search gave
            if not record:
                lines[position] = ['%s: not saved - %s' % (item, why)]
                continue
        if not record:
            lines[position] = ['%s: unknown id' % item]
            continue
        if item != record['id']:       # named by its address (or restored): from here on its id
            item = record['id']
            if job is not None:
                job.ids[position] = item
        if item in seen:
            lines[position] = ['%s: listed twice (saved once)' % item]
            continue
        seen.add(item)
        # checked again now: the list may have changed since the search
        flagged = privacy.record_flags(record, project)
        if flagged and not include_flagged:
            lines[position] = ['%s: skipped - mentions %s (do-not-show list). If the user has looked and agrees, '
                               'download it with include_flagged=True.' % (item, ', '.join(flagged))]
        elif record['type'] == 'image':
            pictures.append((position, item, record, flagged))
        elif record['type'] == 'video':
            if not google_links.is_google_link(record['url']):  # the same video twice: the first id keeps it
                first = claims['keys'].setdefault(video_files.claim_key(record['url'], part), item)
                if first != item:
                    lines[position] = ['%s: not saved again - the same video as %s in this download' % (item, first)]
                    continue
            videos.append((position, item, record, flagged))
        elif record['type'] == 'document':
            documents.append((position, item, record, flagged))
        elif record['type'] == 'post':
            lines[position] = ['%s: this post holds no picture or video; its citation shot: screenshot(%r, mode="post")'
                               % (item, record['url'])]
        else:
            lines[position] = ['%s: news articles are saved with screenshot (and read with read_article)' % item]
    progress = tracking.Progress(job, len(ids), done=len(lines))
    pool = state.ProjectPool(max_workers=min(picture_files.video_workers(), len(videos)), thread_name_prefix='cuttings-video') \
        if videos else None
    try:
        started = [(position, pool.submit(video_files.save_video, item, record, flagged, project, max_height, max_size_mb,
                                          job, progress, claims, part))
                   for position, item, record, flagged in videos]
        if pictures:  # meanwhile, in this thread
            lines.update(picture_files.save_pictures(pictures, project, job, progress, max_px))
        if documents:
            lines.update(document_files.save_documents(documents, project, job, progress, max_size_mb))
        for position, future in started:  # numbered in the order of ids
            done = future.result()
            lines[position] = done() if callable(done) else done
    finally:
        if pool is not None:
            pool.shutdown(wait=True)
            for _, future in started:  # downloaded but not numbered (an error above): no leftovers
                done = future.result() if future.done() and not future.cancelled() else None
                if callable(done):
                    done.discard()
    said = [line for position in sorted(lines) for line in lines[position]]
    return notes + (file_names.apply(said, name, project) if name else said)
