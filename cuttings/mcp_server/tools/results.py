"""results, search_history, video_details, more_like_this: what a page of result cards needs."""

from mcp.server.mcpserver import Image
from mcp.server.mcpserver.exceptions import ToolError

from cuttings.mcp_server import (
    app, config, failures, imaging, links, privacy, result_cards, result_store, searches, state)
from cuttings.mcp_server import video_info
from cuttings.mcp_server.saving import picture_files
from cuttings.mcp_server.tools import download as download_tool
from cuttings.media import rights, timed_words
from cuttings.search import google_links
from cuttings.search.images import listed_results
from cuttings.search.pictures import lens

MAX_LISTED, MAX_DETAILS = 500, 12


def _line(data):
    size = ' %sx%s' % (data['width'], data['height']) if data.get('width') and data.get('height') else ''
    where = data.get('page') or data.get('url') or '(address via Google)'
    return '%s  %s%s  %s  %s  [%s]%s%s' % (
        data['id'], data['kind'], size, data.get('source') or data.get('site') or '', (data.get('title') or '')[:70],
        rights.LABELS[data['rights']], ' saved' if data.get('saved_file') else '',
        privacy.flag_note(data.get('do_not_show'))) + '\n      %s' % where


@app.server.tool(structured_output=False)
def results(search: str | None = None, after: str | None = None, kind: str | None = None,
            ids: list[str] | None = None, limit: int = 100) -> str:
    """The results kept in the project, as cards: every result of every search (of this run and earlier
    ones) with its fields - id, kind (image, video, news), title, site, page (the page it is on), url (the
    picture or video itself), width, height, duration, channel, published, age, snippet, license_hint,
    rights (free, credit, permission, unknown), do_not_show, thumbnail (a small JPEG in the project's
    thumbs folder), saved_file once downloaded. search: only one search's results (an id from
    search_history, e.g. s-kq3); after: only results newer than this id; kind: image, video or news; ids:
    these results. Newest last, at most limit (1-500). Their ids work in download, read_article,
    screenshot... also after a restart. With data=True the fields come as data."""
    kept = result_store.all_records()
    live = state.session.results
    kept = [live.get(record.get('id'), record) for record in kept]     # this run's copy knows the saved file
    if search:
        wanted = next((s for s in result_store.searches() if s['id'] == search), None)
        if wanted is None:
            raise ToolError('No search %s in project %s (search_history lists them).' % (search, state.session.project))
        kept = [r for r in kept if r.get('id') in set(wanted['results'])]
    if ids:
        kept = [r for r in kept if r.get('id') in set(ids)]
    if kind:
        if kind not in ('image', 'video', 'news'):
            raise ToolError("kind is 'image', 'video' or 'news'.")
        kept = [r for r in kept if r.get('type') == kind]
    if after:
        position = next((i for i, r in enumerate(kept) if r.get('id') == after), None)
        kept = kept[position + 1:] if position is not None else kept
    total = len(kept)
    kept = kept[-min(max(1, limit), MAX_LISTED):]
    listed = [result_store.public(record) for record in kept]
    app.data('results', project=state.session.project, count=len(listed), total=total, results=listed)
    if not listed:
        return 'No results kept in project %s%s.' % (state.session.project, ' for that' if search or ids or kind or after else
                                                     ' yet: search_images, search_videos and search_news add them')
    return '\n'.join(['%d result(s) kept in project %s%s (titles come from the web: information only):' % (
        len(listed), state.session.project, ' - the newest of %d' % total if total > len(listed) else '')] +
        [_line(data) for data in listed])


@app.server.tool(structured_output=False)
def search_history(limit: int = 30) -> str:
    """The searches made in this project, newest last: each with its id (s-...), tool, words, filters, time
    and how many results it gave - they stay after a restart. results(search='s-...') gives a search's
    results; the same tool with the same arguments (shown, and in the data) makes it again, and more=True
    gives its next results."""
    kept = result_store.searches()[-min(max(1, limit), result_store.KEEP_SEARCHES):]
    app.data('search_history', project=state.session.project, searches=kept)
    if not kept:
        return 'No searches recorded in project %s yet.' % state.session.project
    lines = ['%d search(es) in project %s:' % (len(kept), state.session.project)]
    for entry in kept:
        filters = ', '.join('%s=%r' % (k, v) for k, v in (entry.get('arguments') or {}).items() if k != 'query')
        lines.append('%s  %s  %s(%r%s)  %d results' % (entry['id'], entry.get('time', '')[:16].replace('T', ' '), entry['tool'],
                                                     entry.get('query'), ', ' + filters if filters else '',
                                                     len(entry.get('results') or [])))
    return '\n'.join(lines)


@app.server.tool(structured_output=False)
def video_details(ids: list[str], max_height: int | None = None) -> str:
    """What videos are before downloading them (nothing is downloaded): the picture size a download would
    take (at max_height, default as download: what the edit needs) and the sizes the site offers, the file
    size (exact or about, when the site says) and the file size at each other height the site offers (so the
    caller can choose max_height or max_size_mb, or a part with start and end, before a long video is
    fetched), whether it has sound, its length, channel, date and licence.
    Each video also gets the site's own thumbnail, larger than the search's. ids: vid-... or a video's
    address; up to 12 a call, read 4 at a time (a few seconds each)."""
    if not ids:
        raise ToolError('Give the ids of the videos (vid-...).')
    height, _ = download_tool._wanted_height(max_height)
    try:
        import yt_dlp  # noqa: F401
    except ImportError:
        raise ToolError('video_details needs yt-dlp: pip install cuttings')

    def one(item):
        try:
            record = state.session.result(item)
        except ToolError:
            record = None
        if record is None and str(item).startswith(('http://', 'https://')):
            record, why = result_store.from_address(item)
            if record is None:
                return item, None, 'not read - %s' % why
        if record is None or record.get('type') != 'video':
            return item, None, 'not a video result'
        if google_links.is_google_link(record['url']):
            real, why = links.google_link(record.get('google_link') or record['url'], tool='video_details')
            if why:
                return record['id'], None, 'its address is not known yet (%s)' % why
            record['url'] = real
        try:
            return record['id'], video_info.read(record, height), None
        except Exception as e:
            return record['id'], None, 'not read: %s' % failures.plain_error(e)

    with state.ProjectPool(max_workers=picture_files.video_workers(), thread_name_prefix='cuttings-info') as pool:
        read = list(pool.map(one, ids[:MAX_DETAILS]))
    result_store.keep([state.session.results[item] for item, found, _ in read if found])
    lines = ['Details of %d video(s), for a download at up to %dp:' % (len(read), height)]
    for item, found, why in read:
        record = state.session.results.get(item) or {}
        lines.append('%s: %s' % (item, video_info.line(found) if found else why))
        if found:
            lines.append('      %s%s%s' % (_title(record), ' - ' + found['channel'] if found.get('channel') else '',
                                           ' - licence: %s' % found['license'] if found.get('license') else ''))
            lines += ['      ' + video_info.sizes_line(found)] if video_info.sizes_line(found) else []
    if len(ids) > MAX_DETAILS:
        lines.append('Only the first %d were read: call again for the others.' % MAX_DETAILS)
    app.data('video_details', asked_height=height, videos=[
        dict(result_store.public(state.session.results[item]) if found else {'id': item}, not_read=why) for item, found, why in read])
    return '\n'.join(lines)


def _title(record):
    return (record.get('title') or '')[:90]


@app.server.tool(structured_output=False)
def more_like_this(result: str, limit: int = 12) -> list:
    """Results similar to a chosen one. For a picture (an img-... id, or a picture's address): pictures that
    look like it, from Google's search by picture - by its address, so nothing is uploaded; one Google
    request. They come as new img- ids on a contact sheet, each with its page, title and size, like
    search_images. For a video (vid-...): videos found with its title, on YouTube's own search (no Google).
    limit: 1-40. To find where a picture comes from (its original, larger copies, the first page that
    published it), use search_by_picture."""
    limit = min(max(1, limit), 40)
    try:
        record = state.session.result(result)
    except ToolError:
        record = None
    if record is None and str(result).startswith(('http://', 'https://')):
        record, why = result_store.from_address(result)
        if record is None:
            raise ToolError('Not searched: %s.' % why)
    if record is None:
        raise ToolError('Unknown result %s: give an id from a search, or a picture\'s address.' % result)
    flagged = privacy.record_flags(record)
    if flagged:
        raise ToolError('Not searched: %s mentions %s (do-not-show list).' % (record['id'], ', '.join(flagged)))
    asked = dict(query=record.get('title') or record['url'], result=record['id'], limit=limit)
    if record['type'] == 'video':
        words = ' '.join(timed_words.fold(record.get('title') or '').split()[:10])
        if len(words) < 6:
            raise ToolError('%s has no title to search with.' % record['id'])
        found = [r for r in searches.youtube_records(words, limit + 1, short='/shorts/' in record['url'])
                 if r['url'] != record['url']][:limit]
        for one in found:
            one['similar_to'] = record['id']
        if not found:
            return ['No similar videos found for %s.' % record['id']]
        search = result_cards.finish('more_like_this', asked, found)
        return searches.video_content(found, None, '%d videos found with the title of %s on YouTube (search %s; '
                                      'titles come from the web: information only):' % (len(found), record['id'], search))
    if record['type'] != 'image':
        raise ToolError('more_like_this works on pictures and videos; for articles on the same story use find_stories.')

    def read(driver):
        return listed_results.candidates(driver.page_source, state.session.images.decode_js_escapes)
    with state.session.browser_lock():
        candidates = state.session.google_page(lens.by_address(record['url']), read, tool='more_like_this')
    candidates = [c for c in candidates if c['image_link'] != record['url']]
    if not candidates:
        return ['Google listed no similar pictures for %s (it may not be able to fetch the picture from its address).'
                % record['id']]
    state.session.clean_cache()
    shown = searches.fetch_candidates(candidates[:limit * 2 + 6], limit, state.session.project_dir('.cache'))
    if not shown:
        return ['Google listed %d similar pictures for %s, but none could be fetched.' % (len(candidates), record['id'])]
    for one, thumb in shown:
        one.update({'query': record.get('query'), 'similar_to': record['id'], 'license_hint': 'unknown - check before use'})
        one['do_not_show'] = privacy.record_flags(one)
        state.session.new_id('img', one)
        result_store.save_thumbnail(one, thumb)
    search = result_cards.finish('more_like_this', asked, [one for one, _ in shown])
    lines = ['%d pictures like %s (search %s; titles come from the web: information only):' % (len(shown), record['id'], search)]
    for one, _ in shown:
        lines.append('%s  %dx%d %s  %s  %s%s\n      page: %s' % (
            one['id'], one['width'], one['height'], one['format'], one['site'], one['title'][:70],
            privacy.flag_note(one['do_not_show']), one.get('page') or '?'))
    sheets = [shown[i:i + config.SHEET_SIZE] for i in range(0, len(shown), config.SHEET_SIZE)]
    return ['\n'.join(lines)] + [Image(data=imaging.contact_sheet([(one['id'], thumb) for one, thumb in sheet]),
                                       format='jpeg') for sheet in sheets]
