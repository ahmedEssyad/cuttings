"""Results as cards: every result's lasting thumbnail, the search recorded in the project, and the data a
reply carries next to its text (the same results, as fields)."""
import re
from concurrent.futures import ThreadPoolExecutor

from cuttings.mcp_server import app, picture_queries, result_store

THUMBNAIL_WORKERS = 12


def youtube_thumbnail(url):
    match = re.search(r'(?:youtube\.com/(?:watch\?v=|shorts/)|youtu\.be/)([\w-]{11})', url or '')
    return 'https://i.ytimg.com/vi/%s/hqdefault.jpg' % match.group(1) if match else None


def thumbnails(records):
    """Give each video or news record (they have their ids) a thumbnail kept in the project: YouTube's own
    for a YouTube video, else the picture of its result card on Google - so videos on TikTok, Instagram,
    Facebook and news sites, and articles, have one too. No page of the result itself is opened."""
    def one(record):
        card = record.pop('picture', None)
        source = youtube_thumbnail(record.get('url')) or card
        picture = picture_queries.thumbnail(source) or (picture_queries.thumbnail(card) if card != source else None)
        if picture is None:
            return
        if source and source.startswith('http'):
            record['thumbnail_url'] = source
        result_store.save_thumbnail(record, picture)
    if records:
        with ThreadPoolExecutor(max_workers=THUMBNAIL_WORKERS, thread_name_prefix='cuttings-card') as pool:
            list(pool.map(one, records))
    result_store.keep(records)
    return records


def finish(tool, asked, records, **also):
    """Record a search in the project (its words and filters, its results) and give the reply its data:
    {'search': its id, 'query', 'count', 'results': [each result's fields]}. Returns the search's id."""
    search = result_store.log_search(tool, asked, records)
    app.data(tool, search=search, query=asked.get('query'), count=len(records),
             results=[result_store.public(record) for record in records], **also)
    return search


def left_out(records, tool, asked):
    """(records not given before by this very search in the project, how many were): for "more"."""
    seen = result_store.shown_before(tool, asked)
    fresh = [r for r in records if not seen.intersection(result_store.keys(r))]
    return fresh, len(records) - len(fresh)
