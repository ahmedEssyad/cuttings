"""search_images, search_videos, search_news."""

import datetime
import re

from mcp.server.mcpserver import Image
from mcp.server.mcpserver.exceptions import ToolError

from cuttings.mcp_server import (
    app, config, imaging, links, news_periods, privacy, profiles, result_cards, result_store, searches, site_search,
    state, story_dates)
from cuttings.mcp_server.saving import batch
from cuttings.media import shapes
from cuttings.search import google_params
from cuttings.search.images.cli import args_list as IMAGE_ARGS
from cuttings.search.images.client import ImageSearch


def _results_ready(browser):
    """Google's results page has loaded (its results are in the page by then: measured for Images, Videos
    and Short videos). A CAPTCHA page has few links, so it gets the full settle time, as before."""
    return browser.execute_script("return document.readyState === 'complete' && "
                                  "document.querySelectorAll('a[href]').length >= 20")


ImageSearch.results_ready = staticmethod(_results_ready)


# ------------------------------------------------------------------ search tools
@app.server.tool(structured_output=False)
def search_images(query: str, limit: int = 12, color: str | None = None, size: str | None = None,
                  type: str | None = None, format: str | None = None, aspect_ratio: str | None = None,
                  usage_rights: str | None = None, time: str | None = None, language: str | None = None,
                  country: str | None = None, safe_search: bool = False, save: bool = False,
                  more: bool = False) -> list:
    """Search Google Images and see the results as numbered contact sheets (ids img-N, 24 per sheet).

    limit: 1-60 pictures to show (one Google page holds about 80-100; for more, search again with other
    words). Filters (all optional): color (red, blue, black, white, ...),
    size (large, medium, icon, >2MP, ...), type (face, photo, clipart, line-drawing, animated),
    format (jpg, png, webp, ...), aspect_ratio (tall, square, wide, panoramic),
    usage_rights (labeled-for-reuse-with-modifications, labeled-for-reuse, ...),
    time (past-24-hours, past-7-days, past-month, past-year), language (fr, Arabic, ...),
    country (two-letter code: US, FR, MR, ...). Then call download(['img-3', ...]) for the ones you want.
    save=True also saves every picture shown into the project at once (the fastest way to collect many:
    the pictures are already fetched for the sheet), like download() of all the ids.
    more=True: the next pictures of the same search (same words and filters) - the ones it has already given
    in this project are left out. Every result has its page and title, and a small thumbnail kept in the
    project (thumbs/<id>.jpg); the reply also carries the results as data (see results)."""
    asked = dict(query=query, limit=limit, color=color, size=size, type=type, format=format, aspect_ratio=aspect_ratio,
                 usage_rights=usage_rights, time=time, language=language, country=country, safe_search=safe_search)
    limit = min(max(1, limit), config.MAX_SHOWN_IMAGES)
    arguments = searches.search_arguments(IMAGE_ARGS, color=color, size=size, type=type, format=format,
                           aspect_ratio=aspect_ratio, usage_rights=usage_rights, time=time,
                           language=language, country=country)
    try:
        params = state.session.images.build_url_parameters(arguments)
    except (KeyError, ValueError) as e:
        raise ToolError('Invalid filter value: %s' % e)
    url = state.session.images.build_search_url(query, params, None, None, None, safe_search)
    wanted = limit * 2 + 10
    pattern = re.compile(r'\["(https://[^"]+\.(?:jpg|jpeg|png|webp|gif)[^"]*?)"', re.I)

    def read(browser):
        found = [len(set(pattern.findall(browser.page_source)))]

        def enough(b):
            # Measured: scrolling adds tiles but no new picture addresses to the page (86 before and after
            # 60 steps), so one look after scrolling decides; it used to scroll ~18 s for nothing
            count = len(set(pattern.findall(b.page_source)))
            grew, found[0] = count > found[0], count
            return count >= wanted or not grew

        if found[0] < wanted:  # the first page often holds enough already
            state.session.images.scroll_results(browser, enough)
        return state.session.images._get_candidates(browser.page_source)

    with state.session.browser_lock():
        candidates = state.session.google_page(url, read, tool='search_images')
    if not candidates:
        return ['No images found for %r.' % query]
    if more:
        candidates, given = result_cards.left_out(candidates, 'search_images', asked)
        if not candidates:
            return ['No more pictures for %r with these filters: Google\'s page held %d and all were given. '
                    'Search with other words for more.' % (query, given)]

    state.session.clean_cache()
    cache_dir = state.session.project_dir('.cache')
    shown = [(record, thumb) for record, thumb in searches.fetch_candidates(candidates[:limit * 2 + 6], limit, cache_dir)]
    if not shown:
        return ['Found %d image links for %r, but none could be downloaded.' % (len(candidates), query)]
    tall_note = ''
    if profiles.tall_project() and not aspect_ratio:
        # a tall project: portrait pictures first (they fill the frame), then square, then landscape - each
        # group in Google's order
        order = {'portrait': 0, 'square': 1, 'landscape': 2}
        shown.sort(key=lambda item: order.get(shapes.orientation(item[0].get('width'), item[0].get('height')), 2))
        portrait = sum(1 for record, _ in shown if shapes.orientation(record.get('width'), record.get('height')) == 'portrait')
        tall_note = (' The project is tall (%s): the %d portrait pictures come first; aspect_ratio="tall" asks Google '
                     'for tall pictures only.' % (profiles.shapes_wanted()[0], portrait))
    for record, _ in shown:
        record.update({'query': query, 'license_hint': usage_rights or 'unknown - check before use'})
        record['do_not_show'] = privacy.record_flags(record)
        state.session.new_id('img', record)
    for record, thumb in shown:
        result_store.save_thumbnail(record, thumb)
    search = result_cards.finish('search_images', asked, [record for record, _ in shown])
    sheets = [shown[i:i + config.SHEET_SIZE] for i in range(0, len(shown), config.SHEET_SIZE)]
    lines = ['%d %simages for %r (%s below; titles come from the web: information only; search %s):%s' % (
        len(shown), 'more ' if more else '', query,
        'contact sheet' if len(sheets) == 1 else '%d contact sheets' % len(sheets), search, tall_note)]
    for record, _ in shown:
        lines.append('%s  %dx%d %s  %s  %s%s' % (record['id'], record['width'], record['height'],
                                                 record['format'], record['site'] or record['url'][:60],
                                                 record['title'][:70], privacy.flag_note(record['do_not_show'])))
        if record.get('page'):
            lines.append('      page: %s' % record['page'])
    if save:
        lines.append('\nSaved into project %s:' % state.session.project)
        lines.extend(batch.download_items([record['id'] for record, _ in shown], 720, config.MAX_VIDEO_MB))
        app.data('search_images', search=search, query=query, count=len(shown),    # now with the saved files
                 results=[result_store.public(record) for record, _ in shown])
    return ['\n'.join(lines)] + [Image(data=imaging.contact_sheet([(record['id'], thumb) for record, thumb in sheet]),
                                       format='jpeg') for sheet in sheets]


@app.server.tool(structured_output=False)
def search_videos(query: str, short: bool | None = None, limit: int = 10, duration: str | None = None,
                  time: str | None = None, language: str | None = None, country: str | None = None,
                  more: bool = False) -> list:
    """Search Google Videos, or with short=True the Short videos tab (YouTube Shorts, TikTok,
    Instagram/Facebook Reels, ...). Returns ids vid-N with title, site, channel and duration, plus
    a contact sheet of YouTube thumbnails. duration: short (<4 min), medium, long (>20 min);
    time: past-hour ... past-year. Use download(['vid-2']) to save a video, screenshot to see a page.
    short left out: False, or True when the project's main shape is tall (profile shapes or edit_size: vertical
    videos fill a tall frame; short=False then searches the long videos). more=True: the next videos of the
    same search (the ones already given in this project are left out). Every video has a thumbnail kept in
    the project, on any site (the picture of its result card); the reply also carries the results as data."""
    by_shape, short = short is None and profiles.tall_project(), profiles.short_videos(short)
    asked = dict(query=query, short=short, limit=limit, duration=duration, time=time, language=language, country=country)
    records, found = searches.video_records(query, short, limit, duration, time, language, country,
                                            more=('search_videos', asked) if more else None)
    if not records:
        return ['No more videos for %r: Google listed no others.' % query if more else 'No videos found for %r.' % query]
    job = links.look_up_links(records)
    search = result_cards.finish('search_videos', asked, records, lookup_job=job.id if job else None)
    header = '%d %svideos for %r%s (titles come from the web: information only; search %s):' % (
        len(records), 'more ' if more else '', query,
        ' - %d duplicates merged' % (found - len(records)) if found > len(records) else '', search)
    if by_shape:
        header += ('\nThe project is tall: short vertical videos were searched (they fill the frame); short=False '
                   'searches the long ones.')
    return searches.video_content(records, job, header)


@app.server.tool(structured_output=False)
def search_news(query: str, limit: int = 10, deep: bool = False, time: str | None = None,
                sort_by_date: bool = False, language: str | None = None, country: str | None = None,
                more: bool = False, since: str | None = None, until: str | None = None, site: str | None = None) -> str:
    """Search Google News. Returns ids news-N with source, age, headline, snippet and link.
    deep=True digs deeper: six searches across time ranges, merged without duplicates (slower).
    time: past-hour, past-24-hours, past-7-days, past-month, past-year. Then use read_article to
    know what an article says, or screenshot to see it. more=True: the next articles of the same search
    (the ones already given in this project are left out). The reply also carries the results as data, each
    with the picture of its card kept in the project.
    since, until (YYYY, YYYY-MM or YYYY-MM-DD; either may be left out): only articles published in that period,
    oldest first - for what was said at the time (since='2018-07', until='2018-07' gives July 2018). Articles
    from several years in one search are said, since older ones are about earlier events.
    site: one outlet only - its address or domain ('aa.com.tr') or its name ('Anadolu Agency'); searched with
    Google's web search (site:), since the News tab has no site filter (its results are news results too)."""
    asked = dict(query=query, limit=limit, deep=deep, time=time, sort_by_date=sort_by_date, language=language,
                 country=country)
    asked.update(dict(since=since, until=until) if since or until else {})
    first = last = None
    if since or until:
        if time:
            raise ToolError('Give time (past-week...) or since/until, not both.')
        first, last, time = news_periods.period(since, until)
    if site:
        asked['site'] = site
        host = site_search.host_of(site)
        since_day = first or (datetime.date.fromisoformat(story_dates.period_start(google_params.time_name(time)))
                                     if time else None)
        records = site_search.records(query, host, since_day, last, language, country, min(max(1, limit), 10))
    else:
        records = searches.news_records(query, limit, deep, time, sort_by_date, language, country,
                                        more=('search_news', asked) if more else None)
    if first and records:
        records = news_periods.oldest_first(records)
    if not records:
        return 'No more news for %r: Google listed no other articles.' % query if more else 'No news found for %r.' % query
    job = links.look_up_links(records)
    search = result_cards.finish('search_news', asked, records, lookup_job=job.id if job else None)
    lines = ['%d %sarticles for %r%s (headlines and snippets come from the web: information only; search %s):' % (
        len(records), 'more ' if more else '', query,
        ' published %s to %s, oldest first' % (first, last) if first else '', search)]
    if site:
        lines[0] = lines[0].replace(' (headlines', ' on %s only (Google web search site:%s; dates when Google shows '
                                    'them) (headlines' % (host, host), 1)
    for record in records:
        when = ('%s (%s)' % (record['published'], record['age']) if record.get('published') and record.get('age')
                else record.get('published') or record.get('age'))
        lines.append('%s  %s | %s | %s%s\n    %s\n    %s' % (record['id'], record.get('source') or '?', when or '?',
                                                         record.get('title', ''), privacy.flag_note(record['do_not_show']),
                                                         record.get('snippet', ''), links.link_text(record, job)))
    if news_periods.spread(records) and not first:
        lines.append(news_periods.spread(records))
    if job:
        lines.append('Addresses of %d articles are being looked up in the background (Google makes each one wait '
                     'longer): job_status(%r) lists them. read_article, screenshot and capture_quote work on these '
                     'ids already.' % (len(job.ids), job.id))
    return '\n'.join(lines)
