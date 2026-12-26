"""An article found on its publisher's own site from its headline."""

from unittest import mock

import pytest

from cuttings.research import publisher_feeds

RSS = '''<?xml version="1.0"?><rss version="2.0"><channel><title>The Outlet</title>
<item><title>Council approves the new bridge over the river</title><link>https://outlet.example/bridge</link></item>
<item><title>Rain expected for the weekend market</title><link>https://outlet.example/rain</link></item>
</channel></rss>'''
ATOM = '''<feed xmlns="http://www.w3.org/2005/Atom"><entry><title>Council approves the new bridge over the river</title>
<link href="https://outlet.example/bridge"/></entry></feed>'''
SITEMAP = '''<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" xmlns:news="http://www.google.com/schemas/sitemap-news/0.9">
<url><loc>https://outlet.example/bridge</loc><news:news><news:title>Council approves the new bridge over the river</news:title></news:news></url></urlset>'''


def test_feeds_a_page_names():
    html = ('<link rel="alternate" type="application/rss+xml" href="/feed?a=1&amp;b=2">'
            '<link rel="stylesheet" href="/s.css"><link type="application/atom+xml" rel="alternate" href="https://o.example/atom">')
    assert publisher_feeds.feed_links(html, 'https://outlet.example/') == ['https://outlet.example/feed?a=1&b=2',
                                                                         'https://o.example/atom']


def test_news_sitemaps_in_robots():
    robots = 'User-agent: *\nSitemap: https://outlet.example/sitemap.xml\nsitemap: https://outlet.example/news-sitemap.xml\n'
    assert publisher_feeds.sitemap_links(robots) == ['https://outlet.example/news-sitemap.xml']


@pytest.mark.parametrize('document', [RSS, ATOM, SITEMAP])
def test_items_of_a_feed_or_a_sitemap(document):
    assert ('Council approves the new bridge over the river', 'https://outlet.example/bridge') in publisher_feeds.items(document)


def test_a_document_with_entities_is_not_read():
    assert publisher_feeds.items('<!DOCTYPE x [<!ENTITY a "b">]><rss><channel><item><title>&a;</title>'
                                 '<link>https://outlet.example/x</link></item></channel></rss>') == []
    assert publisher_feeds.items('not xml at all') == []


def test_the_headline_finds_its_article():
    listed = publisher_feeds.items(RSS)
    assert publisher_feeds.match('Council approves the new bridge over the river', listed) == 'https://outlet.example/bridge'
    assert publisher_feeds.match('Council approves the new bridge over the ...', listed) == 'https://outlet.example/bridge'
    assert publisher_feeds.match('Mayor opens the summer festival in the park', listed) is None
    assert publisher_feeds.match('Bridge', listed) is None                       # too few words to be sure


def test_two_items_as_close_are_not_guessed():
    listed = [('Council approves the new bridge over the river', 'https://outlet.example/1'),
              ('Council approves the new bridge over the river again', 'https://outlet.example/2')]
    assert publisher_feeds.match('Council approves the new bridge over the river', listed) is None


def test_only_news_outlets_count():
    assert publisher_feeds.is_outlet('American daily newspaper')
    assert not publisher_feeds.is_outlet('city in Switzerland')


def test_the_route_from_a_news_result_to_its_article():
    pytest.importorskip('mcp')
    from cuttings.mcp_server import article_routes
    pages = {'search=The+Outlet': b'{"search": [{"id": "Q1", "label": "The Outlet", "description": "city"},'
                                 b' {"id": "Q2", "label": "The Outlet", "description": "daily newspaper"}]}',
             'Q2.json': b'{"entities": {"Q2": {"claims": {"P856": [{"mainsnak": {"datavalue": {"value": "https://outlet.example/"}}}]}}}}',
             'https://outlet.example/': b'<link rel="alternate" type="application/rss+xml" href="/feed">',
             'https://outlet.example/feed': RSS.encode()}

    def get(address, timeout=12):
        return next((body for key, body in pages.items() if address == key or (not key.startswith('http') and key in address)), b'')
    article_routes._sites.clear()
    article_routes._listed.clear()
    with mock.patch.object(article_routes, 'get', side_effect=get):
        found = article_routes.find({'source': 'The Outlet', 'title': 'Council approves the new bridge over the river'})
        missing = article_routes.find({'source': 'The Outlet', 'title': 'Mayor opens the summer festival in the park'})
        unknown = article_routes.find({'source': 'Nobody Knows It', 'title': 'Council approves the new bridge over the river'})
    assert found == ('https://outlet.example/bridge', '')
    assert missing[0] is None and 'feed' in missing[1]
    assert unknown[0] is None and 'not known' in unknown[1]
