"""An outlet's feeds and sitemaps read without a search engine: what each site offers is detected (titles in
a feed or a news sitemap, a headline in the address, a year in a sitemap's name), never listed per site.
Examples from several countries and languages."""

import datetime

from cuttings.research import outlet_archive

RSS = '''<?xml version="1.0"?><rss version="2.0"><channel><title>Premium Times</title>
<item><title>INEC fixes date for governorship election</title><link>https://www.premiumtimesng.com/news/1.html</link>
<pubDate>Wed, 09 Dec 2026 10:00:00 +0100</pubDate></item></channel></rss>'''

ATOM = '''<feed xmlns="http://www.w3.org/2005/Atom"><entry><title>La réforme des retraites au Sénat</title>
<link href="https://www.lemonde.fr/politique/article/2026/03/02/la-reforme.html"/><updated>2026-03-04T08:00:00Z</updated>
</entry><entry><title>Budget</title><link href="https://www.lemonde.fr/b"/><published>2026-03-05T08:00:00Z</published></entry></feed>'''

NEWS_SITEMAP = '''<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"
 xmlns:news="http://www.google.com/schemas/sitemap-news/0.9"><url><loc>https://example.ng/a/123</loc>
<news:news><news:publication_date>2026-11-30T09:00:00+01:00</news:publication_date>
<news:title>Senate passes electoral act amendment</news:title></news:news><lastmod>2026-12-05</lastmod></url></urlset>'''

SLUG_SITEMAP = '''<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
<url><loc>https://www.chezvlane.com/La-limitation-des-mandats-ne-sera-pas-changee_a1234.html</loc><lastmod>2016-05-04</lastmod></url>
<url><loc>https://example.ma/%D8%A7%D9%84%D9%85%D8%A7%D8%AF%D8%A9-99-%D9%85%D9%86-%D8%A7%D9%84%D8%AF%D8%B3%D8%AA%D9%88%D8%B1</loc></url>
<url><loc>https://www.lemonde.fr/politique/article/2019/06/23/le-conseil-constitutionnel-valide-la-loi_123.html</loc></url>
</urlset>'''

CODES = '''<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
<url><loc>https://alakhbar.example/node/4f9a2c81e0</loc><lastmod>2026-01-02</lastmod></url>
<url><loc>https://alakhbar.example/node/77231</loc><lastmod>2026-01-03</lastmod></url></urlset>'''

INDEX = '''<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
<sitemap><loc>https://s.example/sitemap-2009.xml</loc></sitemap>
<sitemap><loc>https://s.example/sitemap-2025.xml</loc></sitemap>
<sitemap><loc>https://s.example/sitemap-2026-03.xml</loc></sitemap>
<sitemap><loc>https://s.example/sitemap-tags.xml</loc></sitemap>
<sitemap><loc>https://s.example/sitemap-opinion.xml</loc><lastmod>2026-06-01</lastmod></sitemap>
<sitemap><loc>https://s.example/sitemap-old-section.xml</loc><lastmod>2012-06-01</lastmod></sitemap>
</sitemapindex>'''


def test_feeds_give_titles_and_dates_in_any_form():
    rss, atom = outlet_archive.entries(RSS), outlet_archive.entries(ATOM)
    assert rss[0]['title'] == 'INEC fixes date for governorship election' and rss[0]['date'] == '2026-12-09'
    assert atom[0]['address'].endswith('la-reforme.html') and atom[0]['date'] == '2026-03-02'   # the address's date first
    assert atom[0]['title_from'] == 'feed' and atom[1]['date'] == '2026-03-05'


def test_a_news_sitemap_has_its_title_and_publication_date():
    entry = outlet_archive.entries(NEWS_SITEMAP)[0]
    assert entry['title'] == 'Senate passes electoral act amendment'
    assert (entry['date'], entry['date_from']) == ('2026-11-30', 'published')


def test_headlines_carried_by_addresses_in_several_languages():
    found = outlet_archive.entries(SLUG_SITEMAP)
    assert found[0]['title'] == 'La limitation des mandats ne sera pas changee'
    assert found[0]['title_from'] == 'address' and found[0]['date_from'] == 'last change'
    assert found[1]['title'] == 'المادة 99 من الدستور'
    assert found[2]['date'] == '2019-06-23' and found[2]['date_from'] == 'address'
    assert not outlet_archive.headless(found)


def test_addresses_of_numbers_or_codes_carry_no_headline():
    found = outlet_archive.entries(CODES)
    assert [e['title'] for e in found] == [None, None]
    assert not outlet_archive.headless(found)            # two entries: too few to judge
    assert outlet_archive.headless(found * 5)
    assert outlet_archive.refused(b'<!DOCTYPE html><title>Attention Required! | Cloudflare</title>')
    assert outlet_archive.slug_title('https://x.example/the-decade-of-facade-reforms') == 'the decade of facade reforms'


def test_an_index_is_read_for_the_years_asked():
    listed = outlet_archive.children(INDEX)
    picked = outlet_archive.pick_children(listed, datetime.date(2025, 1, 1), datetime.date(2026, 12, 19), 8)
    assert picked == ['https://s.example/sitemap-2026-03.xml', 'https://s.example/sitemap-2025.xml',
                      'https://s.example/sitemap-opinion.xml']
    assert outlet_archive.children(RSS) == []


def test_a_sitemap_cut_short_still_gives_its_whole_entries():
    cut = NEWS_SITEMAP.replace('</urlset>', '') + '<url><loc>https://example.ng/a/124</loc><news:news><news:ti'
    entries = outlet_archive.entries(cut)
    assert [e['title'] for e in entries] == ['Senate passes electoral act amendment']


def test_dates_and_ranges():
    assert outlet_archive.address_date('https://www.lemonde.fr/x/2019/06/') == '2019-06'
    assert outlet_archive.in_range('2019-06', datetime.date(2019, 6, 20), datetime.date(2019, 7, 1))
    assert not outlet_archive.in_range('2018', datetime.date(2019, 1, 1), datetime.date(2019, 12, 31))
    assert outlet_archive.sitemaps_named('User-agent: *\nSitemap: https://a.example/s.xml\nsitemap: https://a.example/n.xml') \
        == ['https://a.example/s.xml', 'https://a.example/n.xml']
    assert outlet_archive.entries('<!DOCTYPE x [<!ENTITY a "b">]><rss/>') == []


def test_words_every_headline_of_an_outlet_names_do_not_make_a_match():
    from cuttings.research import story_angles, topic_match
    topic = [story_angles.key_words('troisième mandat Mauritanie')]
    site = ['La Mauritanie participe a la reunion %d' % n for n in range(60)]
    common = topic_match.common_words(topic, site)
    assert common == {'mauritanie'}
    assert not topic_match.best_score(topic, 'Tenue du Troisieme Congres Ordinaire Tabital Pulaagu Mauritanie', common)
    assert topic_match.best_score(topic, 'Ahmed Samba denonce les appels a un troisieme mandat', common) == 2
    # on a site where the country is not everywhere, it counts as before
    assert topic_match.best_score(topic, 'Tenue du Troisieme Congres Ordinaire Tabital Pulaagu Mauritanie') == 2
    nigeria = [story_angles.key_words('Nigeria electoral act')]
    assert topic_match.common_words(nigeria, ['Nigeria: story %d' % n for n in range(60)]) == {'nigeria'}
