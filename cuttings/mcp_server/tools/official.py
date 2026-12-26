"""official_media, brand_palette."""

import io
import re
from urllib.parse import quote

from mcp.server.mcpserver import Image
from mcp.server.mcpserver.exceptions import ToolError

from cuttings.mcp_server import (
    app, config, current_people, failures, formatting, imaging, privacy, profiles, searches,
    state)
from cuttings.mcp_server.tools import search
from cuttings.media import timed_words
from cuttings.research import asset_evidence, facts


def channel_videos(channel, query, limit, tab=None):
    """Videos of a YouTube channel (no download): its own search for query, or a tab ('videos', 'streams')."""
    import yt_dlp
    url = 'https://www.youtube.com/channel/%s/%s' % (channel, tab if tab else 'search?query=%s' % quote(query))
    options = {'quiet': True, 'no_warnings': True, 'extract_flat': True, 'playlistend': limit,
               'proxy': state.session.download_proxy(), 'skip_download': True}
    with yt_dlp.YoutubeDL(options) as ydl:
        info = ydl.extract_info(url, download=False)
    entries, seen = [], set()
    for entry in info.get('entries') or []:
        if entry.get('id') and entry['id'] not in seen:  # YouTube's channel search repeats some videos
            seen.add(entry['id'])
            entries.append(entry)
    return info.get('channel') or info.get('uploader') or info.get('title') or channel, entries[:limit]


def _title_matches(entries, words):
    """The entries whose title has the searched words (any language; a word may start a longer one:
    "keynote" matches "keynotes"), most words first. YouTube's channel search alone returns videos that do
    not mention them (measured: "CEO earnings" gave employee stories and an ad)."""
    wanted = [w for w in timed_words.fold(words).split() if w not in facts.STOPWORDS and len(w) > 1]
    if not wanted:
        return list(entries)
    scored = []
    for position, entry in enumerate(entries):
        title = timed_words.fold(entry.get('title') or '').split()
        hits = sum(1 for w in wanted if any(t.startswith(w) for t in title))
        if hits:
            scored.append((-hits, position, entry))
    return [e for _, _, e in sorted(scored, key=lambda x: (x[0], x[1]))]


@app.server.tool(structured_output=False)
def official_media(entity: str, query: str | None = None, kind: str = 'images', limit: int = 12) -> list:
    """The entity's own material first: higher quality, specific by definition, and the clearest rights.
    kind: images (Google Images limited to the entity's official websites: newsroom, press kits, product
    shots, executive photos) | videos (the entity's own YouTube channel: keynotes, launches, official
    B-roll) | filings (where its regulatory filings are). query narrows it ("Core Ultra", "keynote", "CEO").
    Sites and channel come from the profile (profile add_entity) or Wikidata. Results get ids like the
    searches and are marked official; download() saves them with that in the manifest."""
    found = profiles.entity_with_facts(entity)
    name = found['name']
    words = (query or '').strip()
    if kind == 'filings':
        lines = ['Filings of %s:' % name]
        if found.get('cik'):
            lines.append('SEC EDGAR: https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK=%s (10-K, 10-Q, '
                         '8-K with results; public documents)' % found['cik'])
        if found.get('domains'):
            lines.append('Investor relations: search_news or screenshot on investor pages of %s' % ', '.join(found['domains']))
        return ['\n'.join(lines if len(lines) > 1 else lines + ['No filing ids on Wikidata.'])]
    if kind == 'videos':
        channels = found.get('youtube_channels') or []
        if not channels:
            raise ToolError('No official YouTube channel known for %s (profile add_entity, or Wikidata P2397).' % name)
        limit = min(max(1, limit), 30)
        looked = []
        try:
            if words:
                channel_name, listed = channel_videos(channels[0], words, 60)
                looked.append('its search (%d results)' % len(listed))
                entries = _title_matches(listed, words)
                for tab in ('videos', 'streams'):  # the search missed: look through the uploads themselves
                    if len(entries) >= limit:
                        break
                    try:
                        _, uploads = channel_videos(channels[0], words, 300, tab)
                    except Exception:
                        continue
                    looked.append('its latest %d %s' % (len(uploads), 'uploads' if tab == 'videos' else 'live streams'))
                    known = {e['id'] for e in entries}
                    entries += [e for e in _title_matches(uploads, words) if e['id'] not in known]
            else:
                channel_name, entries = channel_videos(channels[0], '', limit, 'videos')
        except Exception as e:
            raise ToolError('The channel of %s could not be listed: %s' % (name, failures.plain_error(e)))
        entries = entries[:limit]
        if not entries:
            return ['No video on %s\'s own YouTube channel has %r in its title (looked at %s). Try other words, '
                    'or search_videos for coverage by others.' % (name, words, ', '.join(looked) or 'its uploads')]
        lines = ['%d videos from %s\'s own YouTube channel (%s)%s:' % (
            len(entries), name, channel_name, ' whose titles have %r (looked at %s)' % (words, ', '.join(looked))
            if words else ', newest first')]
        tiles, records = [], []
        for e in entries:
            url = 'https://www.youtube.com/watch?v=%s' % e['id']
            record = {'type': 'video', 'url': url, 'title': formatting.short(e.get('title'), config.MAX_TITLE_CHARS), 'site': 'YouTube',
                      'channel': channel_name, 'duration': formatting.clock(e['duration']) if e.get('duration') else '',
                      'query': words, 'official': name, 'page': url,
                      'license_hint': 'official channel of %s: the company keeps the rights; ask or check its press '
                                      'terms before reuse' % name}
            record['do_not_show'] = privacy.record_flags(record)
            state.session.new_id('vid', record)
            records.append(record)
            lines.append('%s  [%s] %s  (official)%s' % (record['id'], record['duration'] or '?', record['title'],
                                                         privacy.flag_note(record['do_not_show'])))

        def thumbnail(record):
            try:
                response = state.session.images.open_url(searches.youtube_thumbnail(record['url']), None, 10, retries=1)
                picture = imaging.open_image(io.BytesIO(response.read(config.MAX_THUMBNAIL_BYTES)))
                picture.load()
                return record['id'], picture
            except Exception:
                return None

        with state.ProjectPool(max_workers=12) as pool:
            tiles = [t for t in pool.map(thumbnail, records[:12]) if t]
        return ['\n'.join(lines)] + ([Image(data=imaging.contact_sheet(tiles), format='jpeg')] if tiles else [])
    if kind != 'images':
        raise ToolError('kind is images, videos or filings.')
    domains = found.get('domains') or []
    if not domains:
        raise ToolError('No official website known for %s (profile add_entity with domains=[...]).' % name)
    sites = ' OR '.join('site:%s' % d for d in domains[:3])
    content = search.search_images('%s %s' % (words or name, sites), limit=limit)
    about_people = bool(re.search(current_people.ROLE_WORDS, words, re.I)) or bool(current_people.people_named(words, found.get('people') or []))
    people_now = current_people.current_people(found) if about_people else []
    people = current_people.with_current(found.get('people') or [], people_now)
    notes = {}
    for record in state.session.results.values():
        if record.get('type') != 'image' or not (record.get('query') or '').endswith(sites):
            continue
        if asset_evidence.on_domain(record.get('page'), domains) or asset_evidence.on_domain(record.get('url'), domains):
            record['official'] = name
            record['license_hint'] = ('official material from %s (%s): usually free for editorial use - check its '
                                      'press terms' % (name, ', '.join(domains[:3])))
        # who is in it: only from the words it came with (its address, its title) - faces are not recognised
        shown = current_people.people_named('%s %s %s' % (record.get('title') or '', asset_evidence.url_words(record.get('url')),
                                            asset_evidence.url_words(record.get('page'))), people)
        record['people'] = [p['name'] for p in shown]
        if shown:
            notes[record['id']] = 'shows (by its address/title): ' + '; '.join(current_people.person_text(p) for p in shown)
        elif about_people:
            notes[record['id']] = ('NO NAME in its title or address: do not use it as anyone\'s photo until it is '
                                   'identified (faces are not recognised)')
    if isinstance(content[0], str):
        text = content[0].replace(' for %r' % ('%s %s' % (words or name, sites)),
                                  ' from %s\'s own sites (%s)' % (name, ', '.join(domains[:3])), 1)
        lines = [line + ('\n      ' + notes[line.split()[0]] if line.split() and line.split()[0] in notes else '')
                 for line in text.split('\n')]
        if about_people and people:
            report = current_people.people_report(found, people_now)
            lines[1:1] = (['Who holds the roles now (newest mention in its own material first):'] + ['  ' + l for l in report]
                          if report else ['No recent own material names the role holders: Wikidata below can be out '
                                          'of date - check before naming anyone.']) + \
                ['Key people, corrected: %s' % '; '.join(current_people.person_text(p) for p in current_people.people_order(people)[:5])]
        content[0] = '\n'.join(lines)
    return content
