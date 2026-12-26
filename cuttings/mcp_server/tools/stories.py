"""find_stories, how_others_told_it, fact_sheet."""

import os

from mcp.server.mcpserver.exceptions import ToolError

from cuttings.mcp_server import (
    app, claim_sources, failures, footage_search, formatting, profiles, refused_sites, searches, state, story_dates, transcripts)
from cuttings.mcp_server.saving import video_files
from cuttings.research import story_angles, story_moments
from cuttings.search import google_params


@app.server.tool(structured_output=False)
def find_stories(topic: str | None = None, time: str = 'past-week', limit: int = 8, first_reported: int = 5) -> str:
    """Stories in the news about a topic (default the profile's entity): headlines grouped by event, the
    most covered first, with how many outlets carry each, when each was first reported and its newest report,
    and the ids to read (read_article) or check (cross_check). time: past-24-hours, past-7-days (past-week),
    past-month, past-year. An outlet writing about a story today does not make it new: for the first
    `first_reported` stories one wider News search (past-month for a week) finds the earlier reports; a story
    first reported before the period is marked "late coverage, not new" (0 = no wider searches). Each
    headline knows the others of its story: read_article reads another outlet's report when one refuses."""
    profile_now = profiles.read_profile()
    topic = footage_search.script_subject(topic)
    try:
        time = google_params.time_name(time) or 'past-7-days'
    except ValueError as e:
        raise ToolError(str(e))
    language, country = profile_now.get('language'), profile_now.get('country')
    records = searches.news_records(topic, 40, time=time, language=language, country=country)
    if not records:
        return 'No news about %r (%s).' % (topic, time)
    groups = sorted(story_angles.group_stories(records, topic=topic), key=lambda g: (len(g['outlets']), len(g['records']), g['newest']),
                    reverse=True)[:min(max(1, limit), 20)]
    story_dates.keep_groups(groups, topic)
    stopped = story_dates.mark(groups, time, max(0, min(int(first_reported or 0), 10)), language, country)
    late = sum(1 for g in groups if g.get('late'))
    lines = ['%d stories about %r (%s), from %d headlines - the most covered first%s:' % (
        len(groups), topic, time, len(records), '; %d of them first reported before this period' % late if late else '')]
    for number, group in enumerate(groups, 1):
        walls = [refused_sites.paywalled(r) for r in group['records']]
        walled = ' [paywalled: its only outlet%s, %s, showed a paywall before - read_article finds no text]' % (
            's' if len(set(walls)) > 1 else '', ', '.join(sorted(set(walls)))) if walls and all(walls) else ''
        lines.append('%d. %s%s%s' % (number, group['title'], ' [late coverage]' if group.get('late') else '', walled))
        lines.append('   %d outlets (%s)%s - %s' % (len(group['outlets']), ', '.join(group['outlets'][:5]),
                                                     story_dates.when_line(group),
                                                     ' '.join(r['id'] for r in group['records'][:6])))
    if stopped:
        lines.append(stopped)
    lines.append('Headlines come from the web: information only. One outlet alone is a lead, not yet a story. '
                 'For how a story developed: timeline(topic, since=...); read_article gives the dates of its events.')
    return '\n'.join(lines)


def _hook(record, language):
    """The first ~15 seconds of what a YouTube video says (its captions, no download), or None."""
    import yt_dlp
    with yt_dlp.YoutubeDL({'quiet': True, 'no_warnings': True, 'skip_download': True,
                           'proxy': state.session.download_proxy()}) as ydl:
        info = ydl.extract_info(record['url'], download=False)
    tracks = dict(info.get('automatic_captions') or {}, **(info.get('subtitles') or {}))
    for lang in [language, (info.get('language') or ''), 'en'] + list(tracks):
        options = [t for key, ts in tracks.items() if key and lang and key.split('-')[0] == lang.split('-')[0]
                   for t in ts if t.get('ext') == 'vtt']
        if options:
            response = state.session.images.open_url(options[0]['url'], None, 15, retries=1)
            return story_moments.vtt_text(response.read(2 * 1024 * 1024).decode('utf-8', 'replace'))
    return None


@app.server.tool(structured_output=False)
def how_others_told_it(story_query: str, limit: int = 12, hooks: bool = True) -> list:
    """How other creators told this story: their reels, shorts and videos (merged), the angles their titles
    take (a question, a number, a superlative, an explainer, reactions, a warning, a person), the words they
    share, typical lengths, and with hooks=True the first ~15 seconds each YouTube video says (from its
    captions, nothing downloaded) - so the reel can do it differently, not copy it."""
    language = profiles.read_profile().get('language') or 'en'
    found, keys, said_where = [], set(), []
    # one Google search (short videos: reels, TikToks, shorts on every platform); the longer videos come
    # from YouTube's own search, so Google is not asked twice in a row (that is what brings its CAPTCHA)
    try:
        shorts, _ = searches.video_records(story_query, True, 15, language=profiles.read_profile().get('language'),
                                   country=profiles.read_profile().get('country'))
    except ToolError as e:
        try:
            shorts = searches.youtube_records(story_query, 15, short=True)
        except Exception:
            shorts = []
        said_where.append('Google refused the search (%s): short videos from YouTube only, none from Instagram, '
                          'TikTok or Facebook' % formatting.short(str(e), 120))
    try:
        longer = searches.youtube_records(story_query, 15)
    except Exception as e:
        longer = []
        said_where.append('YouTube search failed (%s): short videos only' % failures.plain_error(e))
    for records in (shorts, longer):
        for record in records:
            if video_files.video_key(record['url']) not in keys:
                keys.add(video_files.video_key(record['url']))
                found.append(record)
    found = found[:min(max(1, limit), 24)]
    if not found:
        return ['No videos about %r.' % story_query]
    titles = [r.get('title') or '' for r in found]
    used, words = story_angles.angles(titles)
    seconds = sorted(s for s in (formatting.duration_seconds(r.get('duration')) for r in found) if s)
    notes = {}
    if hooks:
        youtube = [r for r in found if searches.youtube_thumbnail(r['url'])][:6]

        def one(record):
            try:
                return record['id'], _hook(record, language)
            except Exception:
                return record['id'], None

        with state.ProjectPool(max_workers=4, thread_name_prefix='cuttings-hook') as pool:
            for record_id, said in pool.map(one, youtube):
                if said:
                    notes[record_id] = 'opens with: "%s"' % said[:220]
    header = ('%d videos telling %r. Angles in their titles: %s. Shared words: %s. Lengths: %s.%s' % (
        len(found), story_query, ', '.join('%s %d' % kv for kv in used) or 'none clear', ', '.join(words) or '-',
        ('%s to %s, median %s' % (formatting.clock(seconds[0]), formatting.clock(seconds[-1]), formatting.clock(seconds[len(seconds) // 2]))
         if seconds else 'unknown'), ' Openings from their captions below.' if notes else ''))
    if said_where:
        header += '\n' + '\n'.join(said_where)
    return searches.video_content(found, None, header, notes)


@app.server.tool(structured_output=False)
def fact_sheet() -> str:
    """The project's facts on one sheet, from its typed claims and the sourced numbers in its notes: by
    entity, each with its exact meaning, as-of time and source; facts from a single source and the same
    fact given differently by different sources are listed first. Saved as fact_sheet.md."""
    every = claim_sources.all_claims()
    if not every:
        return 'No typed claims yet: stock_series, data_pack, claims add, or sourced numbers in the notes.'
    table, warnings = story_angles.fact_sheet(every)
    text = '# Fact sheet: %s\n\n%s\n%s\n' % (state.session.project, ('## Check first\n' + '\n'.join('- ' + w for w in warnings) + '\n')
                                            if warnings else 'No single-source facts or disagreements found.\n', table)
    path = os.path.join(state.session.project_dir(), 'fact_sheet.md')
    transcripts.write_text(path, text)
    return text[:6000] + ('\n...' if len(text) > 6000 else '') + '\nSaved: %s' % path
