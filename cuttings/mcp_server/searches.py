"""Search records shared by several tools: Google Images candidates, videos, news,
YouTube's own search."""

import io
import threading
from concurrent.futures import as_completed, wait as _wait_for

from mcp.server.mcpserver import Image
from mcp.server.mcpserver.exceptions import ToolError

from cuttings.mcp_server import (
    config, formatting, imaging, links, privacy, result_cards, result_store, safety, state)
from cuttings.mcp_server.saving import picture_files
from cuttings.search import google_params
from cuttings.search.news.cli import args_list as NEWS_ARGS
from cuttings.search.news.client import NewsSearch
from cuttings.search.videos.cli import args_list as VIDEO_ARGS
from cuttings.search.videos.client import VideoSearch


def search_arguments(names, **values):
    """The arguments of a search client; a time range said another way (past-week) gets the tools' name."""
    arguments = dict((name, None) for name in names)
    arguments.update(values)
    if 'time' in values:
        try:
            arguments['time'] = google_params.time_name(values['time'])
        except ValueError as e:
            raise ToolError(str(e))
    return arguments


def fetch_candidates(candidates, limit, cache_dir):
    """Fetch search results in parallel until `limit` real pictures have arrived; [(record, thumbnail)] in
    the search's order. Slow or failing sites do not hold the others up (one retry, 8 s each, and once
    enough pictures are in, better-ranked ones still loading get SEARCH_GRACE more). The full files stay
    in the cache for download(); only a thumbnail is kept in memory."""
    stop = threading.Event()

    def fetch(candidate):
        if stop.is_set():
            return None
        with picture_files.site_slot(candidate['image_link']):
            if stop.is_set():
                return None
            status, message, temp_path = state.session.images.fetch_to_file(
                candidate['image_link'], cache_dir, socket_timeout=8, max_size=20 * 1024 * 1024, retries=1)
        if status != 'success':
            return None
        try:
            with imaging.open_image(temp_path) as picture:
                width, height = picture.size
                if width * height > config.MAX_FETCHED_PIXELS:  # header only; not decoded yet
                    raise ValueError('too many pixels')
                picture.draft('RGB', (config.TILE_WIDTH * 2, config.TILE_HEIGHT * 2))  # JPEG: decode at a smaller size
                thumb = picture.convert('RGB')
                thumb.thumbnail((config.TILE_WIDTH, config.TILE_HEIGHT))
        except Exception:
            state.session.images.remove_file(temp_path)
            return None
        record = {'type': 'image', 'url': candidate['image_link'], 'page': candidate.get('image_source') or '',
                  'site': candidate.get('image_host') or safety.host_of(candidate['image_link']),
                  'title': formatting.short(candidate.get('image_description'), config.MAX_TITLE_CHARS),
                  'format': candidate.get('image_format') or '', 'width': width, 'height': height,
                  'cached_file': temp_path, 'site_name': candidate.get('image_site_name') or None,
                  'thumbnail_url': candidate.get('image_thumbnail_url') or None}
        return record, thumb

    def discard(future):
        try:
            found = future.result()
        except BaseException:
            return
        if found:
            state.session.images.remove_file(found[0]['cached_file'])

    pool = state.ProjectPool(max_workers=config.SEARCH_WORKERS, thread_name_prefix='cuttings-fetch')
    futures = [pool.submit(fetch, candidate) for candidate in candidates]
    rank = {future: i for i, future in enumerate(futures)}
    got = {}
    try:
        for future in as_completed(futures):
            found = future.result()
            if found:
                got[rank[future]] = found
                if len(got) >= limit:
                    break
        if len(got) >= limit:
            # better-ranked ones not collected yet: finished meanwhile, or still loading (a little longer)
            cutoff = sorted(got)[limit - 1]
            better = [f for f in futures if rank[f] < cutoff and rank[f] not in got]
            _wait_for([f for f in better if not f.done()], timeout=config.SEARCH_GRACE)
            for f in better:
                if f.done() and not f.cancelled() and f.result():
                    got[rank[f]] = f.result()
    finally:
        stop.set()
        pool.shutdown(wait=False, cancel_futures=True)
    chosen = sorted(got)[:limit]
    for i, future in enumerate(futures):
        if i not in chosen:
            future.add_done_callback(discard)  # runs now when finished, else when it finishes
    return [got[i] for i in chosen]


def youtube_thumbnail(url):
    return result_cards.youtube_thumbnail(url)


def video_records(query, short=False, limit=10, duration=None, time=None, language=None, country=None, more=None):
    """(records with ids vid-N, how many Google gave before duplicates were merged). Each has a thumbnail
    kept in the project. more: (tool, what was asked) - the next results of that search: the ones it has
    already given in this project are left out."""
    limit = min(max(1, limit), 30)
    wanted = limit if not more else min(limit + len(result_store.shown_before(*more)), 60)
    arguments = search_arguments(VIDEO_ARGS, short=short, duration=duration, time=time, language=language,
                           country=country, links_only=True, silent_mode=True, proxy=state.session.browser_proxy(),
                           resolve_in_browser=False)
    videos = VideoSearch()

    def run(browser, visible):
        arguments.update(show_browser=visible, captcha_timeout=0)
        return videos.search(query, wanted, arguments, browser)

    with state.session.browser_lock():
        results = state.session.google_search(run, '%s: %s' % ('short videos' if short else 'videos', query))
    if not results:
        return [], 0
    found = len(results)
    records = []
    merged = links.merge_duplicates(results)
    if more:
        merged, found = result_cards.left_out(merged, *more)[0][:limit], 0
    for result in merged:
        record = dict(result, type='video', query=query)
        record['title'] = formatting.short(record.get('title'), config.MAX_TITLE_CHARS)
        record['channel'] = formatting.short(record.get('channel'), 80)
        record['do_not_show'] = privacy.record_flags(record)
        state.session.new_id('vid', record)
        records.append(record)
    return result_cards.thumbnails(records), found


def video_content(records, job, header, notes=None):
    """The reply for video records: one line each (with an optional note under it), and a sheet of the
    YouTube thumbnails."""
    lines = [header]
    for record in records:
        lines.append('%s  [%s] %s  %s%s%s  %s%s' % (
            record['id'], record.get('duration') or '?', record.get('title', ''), record.get('site', ''),
            (' / ' + record['channel']) if record.get('channel') else '',
            ' (also on %s)' % ', '.join(record['also_on']) if record.get('also_on') else '',
            links.link_text(record, job), privacy.flag_note(record.get('do_not_show'))))
        if notes and notes.get(record['id']):
            lines.append('      ' + notes[record['id']])

    def thumbnail(record):
        try:
            if record.get('thumbnail'):     # kept in the project by the search
                picture = imaging.open_image(record['thumbnail'])
                picture.load()
                return record['id'], picture
            response = state.session.images.open_url(youtube_thumbnail(record['url']), None, 10, retries=1)
            picture = imaging.open_image(io.BytesIO(response.read(config.MAX_THUMBNAIL_BYTES)))
            picture.load()
            return record['id'], picture
        except Exception:
            return None

    with_thumbnail = [r for r in records if r.get('thumbnail') or youtube_thumbnail(r['url'])][:config.SHEET_SIZE]
    with state.ProjectPool(max_workers=12, thread_name_prefix='cuttings-thumb') as pool:
        tiles = [tile for tile in pool.map(thumbnail, with_thumbnail) if tile]
    if job:
        lines.append('Addresses of %d videos are being looked up in the background (Google makes each one wait '
                     'longer): job_status(%r) lists them. download works on these ids already.' % (len(job.ids), job.id))
    content = ['\n'.join(lines)]
    if tiles:
        content.append(Image(data=imaging.contact_sheet(tiles), format='jpeg'))
    return content


def news_records(query, limit, deep=False, time=None, sort_by_date=False, language=None, country=None, more=None):
    """Google News results as records with ids (news-N), each with the thumbnail of its card kept in the
    project. more: (tool, what was asked) - the next results of that search."""
    limit = min(max(1, limit), 100)
    wanted = limit if not more else min(limit + len(result_store.shown_before(*more)), 150)
    arguments = search_arguments(NEWS_ARGS, deep=deep, time=time, sort_by_date=sort_by_date, language=language,
                           country=country, links_only=True, silent_mode=True, proxy=state.session.browser_proxy(),
                           resolve_in_browser=False)
    news = NewsSearch()

    def run(browser, visible):
        arguments.update(show_browser=visible, captcha_timeout=0)
        return news.search(query, wanted, arguments, browser)

    with state.session.browser_lock():
        results = state.session.google_search(run, 'news: %s' % query)
    records = []
    if more:
        results = result_cards.left_out(results or [], *more)[0][:limit]
    for result in results or []:
        record = dict(result, type='news', query=query)
        record['title'] = formatting.short(record.get('title'), config.MAX_TITLE_CHARS)
        record['snippet'] = formatting.short(record.get('snippet'), config.MAX_SNIPPET_CHARS)
        record['do_not_show'] = privacy.record_flags(record)
        state.session.new_id('news', record)
        records.append(record)
    return result_cards.thumbnails(records)


def youtube_records(query, limit, short=False):
    """Video records (ids vid-N) from YouTube's own search through yt-dlp (no Google, no download).
    short: shorts (up to 3 minutes)."""
    import yt_dlp
    options = {'quiet': True, 'no_warnings': True, 'extract_flat': True, 'skip_download': True,
               'proxy': state.session.download_proxy()}
    with yt_dlp.YoutubeDL(options) as ydl:
        info = ydl.extract_info('ytsearch%d:%s' % (limit * 2 if short else limit, query + (' #shorts' if short else '')),
                                download=False)
    records = []
    for entry in info.get('entries') or []:
        seconds = entry.get('duration')
        if not entry.get('id') or (short and seconds and seconds > 180) or (not short and seconds and seconds <= 60):
            continue
        record = {'type': 'video', 'query': query, 'site': 'YouTube', 'source': 'YouTube search',
                  'url': ('https://www.youtube.com/shorts/%s' if short else 'https://www.youtube.com/watch?v=%s') % entry['id'],
                  'title': formatting.short(entry.get('title'), config.MAX_TITLE_CHARS), 'channel': formatting.short(entry.get('channel') or entry.get('uploader'), 80),
                  'duration': formatting.clock(seconds) if seconds else None}
        record['do_not_show'] = privacy.record_flags(record)
        state.session.new_id('vid', record)
        records.append(record)
        if len(records) >= limit:
            break
    return result_cards.thumbnails(records)
