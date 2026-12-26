"""One site's pages about something, through Google's web search with site: and a date range (search/
web_results.py), in the Google lane. The results are news results (news-N): read_article, headline_card, the
link lookup and the story map take them as they take the News tab's."""

import re

from mcp.server.mcpserver.exceptions import ToolError

from cuttings.mcp_server import formatting, privacy, safety, state
from cuttings.search import web_results

MOST = 10       # one page of web results


def host_of(site):
    """The host of a site given as an address, a domain ('aa.com.tr') or an outlet's name ('Anadolu Agency': its site
    from the project's results of it, else Wikidata), or ToolError."""
    from cuttings.mcp_server import article_routes      # (it imports the session's services)
    text = (site or '').strip()
    if re.match(r'^(https?://)?([\w-]+\.)+[a-z]{2,}(/.*)?$', text, re.I):
        host = safety.host_of(text if '://' in text else 'https://' + text)
    else:
        found = article_routes.outlet_site(text)
        host = safety.host_of(found) if found else ''
    if not host:
        raise ToolError('The site of %r is not known: give its address (aa.com.tr).' % site)
    return host[4:] if host.startswith('www.') else host


def records(query, site, since=None, until=None, language=None, country=None, limit=MOST):
    """[news records] for query on site, published in since..until (dates or None)."""
    url = web_results.search_url(query, site, since, until, language, country)

    def run(driver, visible):
        driver.get(url)
        state.session.images.settle(driver)
        return driver.execute_script(web_results.READ_JS) or []
    with state.session.browser_lock():
        rows = state.session.google_search(run, 'web: site:%s %s' % (site, query))
    found = []
    for row in rows or []:
        record = web_results.parse(row)
        if not record or (site and not (record['site'] == site or record['site'].endswith('.' + site))):
            continue
        record = dict(record, type='news', query=query, found_by='web search site:%s' % site)
        record['title'] = formatting.short(record['title'], 200)
        record['do_not_show'] = privacy.record_flags(record)
        state.session.new_id('news', record)
        found.append(record)
        if len(found) >= limit:
            break
    return found
