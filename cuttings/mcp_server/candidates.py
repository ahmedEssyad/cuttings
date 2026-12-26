"""Looking for material for one line of a script: its entities' official sites, then Wikimedia Commons, with
the line's own product or event names; Google Images for a line still short. Nothing is downloaded."""

import re

from mcp.server.mcpserver.exceptions import ToolError

from cuttings.mcp_server import state
from cuttings.research import asset_evidence


WIDER_WORDS = 5
BUSY = 'commons is busy'       # the cache's key for it
PAID = ('shutterstock.', 'istockphoto.', 'gettyimages.', 'stock.adobe.', 'dreamstime.', 'depositphotos.', '123rf.', 'alamy.',
        'canstockphoto.', 'bigstockphoto.', 'pond5.', 'storyblocks.', 'stocksy.')


def ids_in(content):
    text = content[0] if isinstance(content, list) and content else str(content)
    return [line.split()[0] for line in text.splitlines() if re.match(r'^(img|vid)-\w+\s', line)]


def find(needs, per_line, words=(), cache=None):
    """[{'id', 'how'}] for what a line needs (coverage_line's 'needs'), in the order found; a search that
    failed is {'failed': the tool, 'why': its message}. words: what a line without such names is about
    ("desert"): Commons is asked for the entity with each of them first, so its lines do not all get the same
    pictures. cache: a dict kept over a script's lines: the same search is not sent twice."""
    found = []
    terms = ' '.join(needs['terms'][:3])
    for entity in needs['entities'][:2]:
        found += official(entity, terms, per_line, cache)
        for more in ([terms] if terms else list(words)[:2]) + ([''] if words else [] if terms else ['']):
            answer = commons('%s %s' % (entity['name'], more), per_line, cache)
            found += answer
            if any(f.get('failed') for f in answer) or (words and len(found) >= 2 * per_line):
                break
    seen = set()
    return [f for f in found if f.get('failed') or not (f['id'] in seen or seen.add(f['id']))]


def find_wider(entity, words, per_line, cache=None):
    """One Google Images search for a line the official sites and Commons did not fill: the entity with the
    line's own words. Same answer as find."""
    return google(' '.join([entity['name']] + list(words)[:WIDER_WORDS]), per_line, cache)


def official(entity, terms, per_line, cache=None):
    from cuttings.mcp_server.tools import official as tool        # tools import the services
    return _asked(cache, 'official_media', 'official', per_line, entity['name'], terms,
                  lambda: tool.official_media(entity['name'], query=terms or None, limit=per_line))


def commons(query, per_line, cache=None):
    """One search on Wikimedia Commons. Once it said it is too busy, it is left alone until cache forgets BUSY:
    every new try waits for nothing."""
    from cuttings.mcp_server.tools import commons as tool
    if cache and cache.get(BUSY):
        return [{'failed': 'search_commons', 'why': cache[BUSY]}]
    answer = _asked(cache, 'search_commons', 'Commons, free licence', per_line, query, '',
                    lambda: tool.search_commons(query, limit=per_line))
    if cache is not None and any('too busy' in f.get('why', '') for f in answer):
        cache[BUSY] = answer[0]['why']
    return answer


def google(query, per_line, cache=None):
    """One Google Images search. These pictures' rights are not known; the previews of paid picture sites
    (watermarked, to be bought) are left out."""
    from cuttings.mcp_server.tools import search
    found = _asked(cache, 'search_images', 'Google', per_line + 6, query,
                   lambda: search.search_images(query, limit=per_line + 6, safe_search=True))
    return [f for f in found if f.get('failed') or not _to_buy(state.session.results.get(f['id']) or {})][:per_line]


def _to_buy(record):
    return any(site in asset_evidence.site_of(record.get(key)) for key in ('page', 'url') for site in PAID)


def _asked(cache, tool, how, per_line, *what):
    """One search's answer (what: its words, then the search itself), from the cache when it was sent before."""
    key, search = (tool, per_line) + what[:-1], what[-1]
    if cache is not None and key in cache:
        return list(cache[key])
    try:
        answer = [{'id': i, 'how': how} for i in ids_in(search())[:per_line]]
    except ToolError as e:
        return [{'failed': tool, 'why': str(e)}]
    if cache is not None:
        cache[key] = answer
    return list(answer)
