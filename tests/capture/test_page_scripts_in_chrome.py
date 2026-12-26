"""capture_quote's page scripts in a real Chrome (no network): finding a passage written with the
characters real news pages use, ignoring hidden copies, and noticing an overlay over the article.
Runs only with CUTTINGS_BROWSER_TESTS=1 (needs Google Chrome)."""

import os
import unittest

import pytest

pytest.importorskip('mcp')

from cuttings.capture import blocking, clean_crops, page_shots  # noqa: E402
from cuttings.mcp_server import browsing, metadata, page_scripts  # noqa: E402
from cuttings.mcp_server.tools import quote  # noqa: E402
from cuttings.search import google_links  # noqa: E402
from cuttings.search.images import client  # noqa: E402

SENTENCE = 'Its shares jumped by 17% on Thursday, after briefly surging by almost 40% when trading in the firm began.'

# The same sentence as a news site may write it: a soft hyphen, a thin space before "%", a no-break
# space, numbers in their own spans, a link in the middle; and a hidden copy earlier in the page.
PAGE = u"""<html><head><meta charset="utf-8"></head><body style="width:1100px;margin:40px">
<div style="display:none"><div><p>Its shares jumped by 17% on Thursday, after briefly surging by almost 40% when trading in the firm began.</p></div></div>
<h1>Anthropic’s first day</h1>
<img src="data:image/gif;base64,R0lGODlhAQABAAAAACw=" style="width:900px;height:500px;background:#ccc">
<p style="font-size:20px">Some text before. Its sha­res jum­ped by <span class="num">17</span> % on Thurs­day,
after briefly <a href="#x">surging</a> by almost <span>40</span> % when trading in the firm began. More text after.</p>
<p style="font-size:20px">“We’re thrilled,” the chief executive said — adding that demand was strong…</p>
</body></html>"""

COVERED = PAGE.replace('</body>', '<div style="position:fixed;inset:0;background:#fff;z-index:9;font-size:30px">'
                                  'To continue, please confirm that you are human.</div></body>')

HEADER_PAGE = u"""<html><head><meta charset="utf-8"><meta property="og:title" content="Anthropic shares slide after a record first day">
</head><body style="margin:0;font-family:Arial;width:1260px">
<nav id="nav" style="height:60px;background:#036">Home News Markets</nav>
<div style="display:flex"><main style="width:820px;padding:20px 40px">
<div class="article-kicker" style="font-size:14px">Markets</div>
<h1 style="font-size:44px">Anthropic shares slide after a record first day</h1>
<div class="article-standfirst" style="font-size:20px">After a record first day, the shares gave back gains.
<ul id="related"><li><a href="/a">Live: markets today</a></li><li><a href="/b">Analysis: what next</a></li></ul></div>
<iframe id="ad" style="width:700px;height:90px;border:0" srcdoc="ad"></iframe>
<div class="byline-row" style="display:flex;gap:20px">
<img id="avatar" style="width:40px;height:40px;background:#ccc" src="data:image/gif;base64,R0lGODlhAQABAAAAACw=">
<address id="byline">By <a rel="author" href="/profile/jane-roe">Jane Roe</a> and <a rel="author" href="/profile/sam-poe">Sam Poe</a></address>
<div id="share" class="share-tools"><button>Share on X</button><button>Email</button></div></div>
<time datetime="2026-11-19T17:00:00Z">19 Nov 2026 12.00 EST</time>
<figure id="photo" style="margin:20px 0"><img style="width:700px;height:400px;background:#999" src="data:image/gif;base64,R0lGODlhAQABAAAAACw="></figure>
<p>Body text.</p></main>
<aside class="right-rail" style="width:300px"><h2>Most read</h2><p>Other stories</p></aside></div>
</body></html>"""
FEED_PAGE = u"""<html><head><meta charset="utf-8"></head><body style="width:700px">
<article id="p1" style="height:120px">a kutcher @aplusk <a href="/aplusk/status/3">21 Nov</a> Acceleration in change means listening.</article>
<article id="p2" style="height:120px">a kutcher @aplusk <a href="/aplusk/status/2">19 Nov</a> It’s really the
manifestation of trust. Kind of cool when <b>that</b> works out.</article>
<article id="p3" style="height:120px">a kutcher <time datetime="2026-11-08T15:00:00.000Z">Nov 8</time> Tech headlines.</article>
</body></html>"""
GATED_PAGE = u"""<html><head><meta charset="utf-8"></head><body style="width:900px;margin:40px">
<p>The first paragraph is shown to everyone.</p>
<div style="display:none"><p>Its shares jumped by 17% on Thursday, after briefly surging.</p></div>
<div class="gate"><h2>Enjoy reading free journalism from around the world? Sign in now.</h2>
<p>It’s quick and easy. Sign in / Create a free account</p></div></body></html>"""

# An article as such pages are met in practice: an "Advertisement" label and an ad between paragraphs, share buttons
# floating in the margin next to the text, a side rail, a standfirst wider than the headline.
CLUTTER_PAGE = u"""<html><head><meta charset="utf-8"><meta property="og:site_name" content="The Daily Example">
<meta property="article:published_time" content="2026-11-20T09:00:00Z"></head>
<body style="margin:0;font-family:Arial;width:1260px"><div style="display:flex">
<main style="width:760px;padding:20px 40px;position:relative">
<h1 style="font-size:40px;width:520px">Launch delayed after a late fault</h1>
<div class="article-standfirst" style="font-size:20px;width:740px">The rocket stayed on the pad on Thursday while
engineers looked at a valve, the company said in a short statement.</div>
<div class="byline"><a rel="author" href="/profile/ana-ruiz">Ana Ruiz</a></div>
<div id="share" class="share-rail" style="position:absolute;left:0;top:420px;width:36px"><button>X</button><button>f</button></div>
<p id="before" style="font-size:20px;line-height:30px">Engineers worked through the night on the pad. They said the
fault was found in a routine check and that the vehicle itself was not damaged in any way at all.</p>
<div id="adlabel" style="font-size:11px;color:#888">Advertisement</div>
<div id="ad" style="height:250px;background:#eee"></div>
<p id="quote" style="font-size:20px;line-height:30px">The next attempt is planned for Saturday at the earliest. Its
launch window opens at 6 a.m. local time and lasts two hours, the company said in a statement on Thursday.</p>
<p id="after" style="font-size:20px;line-height:30px">Officials did not say what caused the fault. More checks are
planned before the next attempt, and weather could also delay it again.</p>
</main><aside class="right-rail" style="width:300px;padding-top:400px"><p id="rail">Most read: other stories</p></aside>
</div></body></html>"""

# anthropic.com's layout: the headline, a large picture, then the first paragraph and the date beside it
HERO_PAGE = u"""<html><head><meta charset="utf-8"></head><body style="margin:0;font-family:Arial;width:1260px">
<main style="padding:40px"><h1 style="font-size:56px;line-height:64px;width:900px">Updating the alignment and AI R&amp;D
risk assessments from our August Risk Report</h1>
<figure id="hero" style="margin:0"><img style="width:1100px;height:600px;background:#999" src="data:image/gif;base64,R0lGODlhAQABAAAAACw="></figure>
<div style="display:flex"><p class="article-summary" style="width:700px;font-size:22px">In August 2026, we published our most
recent Risk Report, a regular assessment of the level of risk.</p>
<div class="publish-date" style="margin-left:200px">Published <time datetime="2026-12-10">Dec 10, 2026</time></div></div>
</main></body></html>"""

# LA Times' terms notice: an empty static custom element whose shadow root draws a fixed layer over the page
SHADOW_NOTICE_PAGE = PAGE.replace('</body>', '''<modality-custom-element id="notice" role="dialog"></modality-custom-element>
<script>document.getElementById('notice').attachShadow({mode: 'open'}).innerHTML =
'<div style="position:fixed;inset:0;background:rgba(0,0,0,.5);z-index:99"><p style="background:#fff;font-size:20px">' +
'Legal Terms and Privacy. By continuing, you agree to our Terms of Service. CONTINUE</p></div>';</script></body>''')


@unittest.skipUnless(os.environ.get('CUTTINGS_BROWSER_TESTS') == '1', 'set CUTTINGS_BROWSER_TESTS=1 (needs Chrome)')
class TestQuoteScriptsInChrome(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.browser = client.ImageSearch().start_browser(None, False)
        page_shots.set_screenshot_size(cls.browser, 1280)

    @classmethod
    def tearDownClass(cls):
        cls.browser.quit()

    def load(self, html):
        self.browser.get('data:text/html;charset=utf-8,' + html.replace('%', '%25').replace('#', '%23'))

    def test_sentence_with_real_page_characters_is_found_in_the_visible_copy(self):
        self.load(PAGE)
        found = self.browser.execute_script(page_scripts.FIND_QUOTE_JS, SENTENCE)
        # only the visible copy: the hidden one (display:none ancestor) is not part of the page's text
        self.assertEqual(found, {'found': True, 'count': 1})
        area = quote._measure_quote(self.browser)
        self.assertIsNone(area['covered'])
        # the area is around the visible paragraph, below the 500 px picture, not at the top of the page
        self.assertGreater(area['y'], 500)

    def test_curly_quotes_dashes_and_ellipsis(self):
        self.load(PAGE)
        found = self.browser.execute_script(page_scripts.FIND_QUOTE_JS,
                                            '"We\'re thrilled," the chief executive said - adding that demand was strong...')
        self.assertTrue(found['found'])

    def test_an_overlay_over_the_article_is_noticed(self):
        self.load(COVERED)
        self.assertTrue(self.browser.execute_script(page_scripts.FIND_QUOTE_JS, SENTENCE)['found'])
        area = quote._measure_quote(self.browser)
        self.assertIn('confirm that you are human', area['covered'])
        self.assertEqual(blocking.blocked_reason('', area['covered']), 'the site showed a bot check')

    def test_highlight_shows_in_the_capture(self):
        import tempfile
        self.load(PAGE)
        self.browser.execute_script(page_scripts.FIND_QUOTE_JS, SENTENCE)
        area = quote._measure_quote(self.browser)
        path = os.path.join(tempfile.mkdtemp(), 'quote.png')
        page_shots.save_png(self.browser, path, area)
        self.assertGreater(quote._highlight_pixels(path), quote.MIN_HIGHLIGHT_PIXELS)

    def test_headline_card_finds_the_header_and_hides_clutter(self):
        from cuttings.capture import headline
        self.load(HEADER_PAGE)
        parts = self.browser.execute_script(headline.HEADLINE_JS)
        self.assertEqual((parts['headline'], parts['kicker']), ('Anthropic shares slide after a record first day', 'Markets'))
        self.assertEqual(parts['byline'], 'By Jane Roe and Sam Poe')  # the whole byline, without the share buttons
        self.assertEqual(parts['datetime'], '2026-11-19T17:00:00Z')
        self.assertLess(parts['clip']['width'], 900)   # the headline's column, not the side rail
        self.assertLess(parts['clip']['y'], 130)        # from the kicker...
        hidden = self.browser.execute_script(headline.HIDE_CLUTTER_JS, parts['clip'])
        state = self.browser.execute_script("""return ['nav', 'ad', 'share', 'related', 'photo', 'avatar', 'byline']
            .map(id => getComputedStyle(document.getElementById(id)).visibility)""")
        self.assertEqual(state, ['hidden', 'hidden', 'hidden', 'hidden', 'hidden', 'visible', 'visible'])
        self.assertEqual(hidden, 5)

    def test_headline_crop_leaves_out_parts_beyond_a_picture(self):
        from cuttings.capture import headline
        self.load(HERO_PAGE)
        parts = self.browser.execute_script(headline.HEADLINE_JS)
        self.assertIn('date', parts['apart'])
        self.assertLess(parts['clip']['height'], 300)   # the headline's lines, not past the 600 px picture

    def test_a_notice_drawn_in_a_shadow_root_is_seen_and_hidden(self):
        self.load(SHADOW_NOTICE_PAGE)
        self.assertTrue(self.browser.execute_script(page_scripts.FIND_QUOTE_JS, SENTENCE)['found'])
        area = quote._measure_quote(self.browser)
        self.assertIn('Legal Terms and Privacy', area['covered'])
        self.assertTrue(quote._plain_popup(area['covered']))
        self.assertEqual(page_scripts.hide_overlays(self.browser), 1)
        self.assertIsNone(quote._measure_quote(self.browser)['covered'])
        self.browser.execute_script(page_scripts.RESTORE_OVERLAYS_JS)
        self.assertEqual(page_scripts.hide_overlays(self.browser), 1)   # listed again after a restore

    def test_quote_crop_is_whole_lines_of_its_column_without_clutter(self):
        self.load(CLUTTER_PAGE)
        self.assertTrue(self.browser.execute_script(page_scripts.FIND_QUOTE_JS, 'The next attempt is planned for Saturday')['found'])
        area = quote._measure_quote(self.browser)
        boxes = self.browser.execute_script("""const b = id => { const r = document.getElementById(id).getBoundingClientRect();
            return {top: r.top + scrollY, bottom: r.bottom + scrollY, left: r.left + scrollX, right: r.right + scrollX}; };
            return {quote: b('quote'), after: b('after'), ad: b('ad'), share: b('share')};""")
        # the context stops at the ad: nothing above the quote's paragraph, the next paragraph below in whole lines
        self.assertGreaterEqual(area['y'], boxes['ad']['bottom'] - 1)
        bottom = area['y'] + area['height']
        lines = self.browser.execute_script("""const r = document.createRange();
            r.selectNodeContents(document.getElementById('after'));
            return Array.from(r.getClientRects()).map(x => [x.top + scrollY, x.bottom + scrollY]);""")
        self.assertGreater(bottom, boxes['quote']['bottom'])            # some context below...
        self.assertFalse([l for l in lines if l[0] < bottom < l[1]])   # ...in whole lines
        area, tidy = clean_crops.tidy_crop(self.browser, area)
        self.assertEqual(tidy['crossing'], 0)
        self.assertEqual(self.browser.execute_script("return getComputedStyle(document.getElementById('quote')).visibility"), 'visible')
        self.browser.execute_script(clean_crops.RESTORE_TIDY_JS)

    def test_tidy_hides_labels_share_buttons_and_cut_lines(self):
        self.load(CLUTTER_PAGE)
        # an area cutting the share rail and half of a line of the paragraph before
        before = self.browser.execute_script("const r = document.getElementById('before').getBoundingClientRect();"
                                             "return {x: 0, y: r.top + scrollY + 40, width: 820, height: 600};")
        area, tidy = clean_crops.tidy_crop(self.browser, before)
        state = self.browser.execute_script("""return ['adlabel', 'share', 'before', 'quote']
            .map(id => getComputedStyle(document.getElementById(id)).visibility)""")
        self.assertEqual(state, ['hidden', 'hidden', 'hidden', 'visible'])
        self.assertIn('Advertisement', tidy['labels'])
        self.browser.execute_script(clean_crops.RESTORE_TIDY_JS)
        self.assertEqual(self.browser.execute_script("return getComputedStyle(document.getElementById('share')).visibility"), 'visible')

    def test_headline_crop_holds_the_whole_standfirst(self):
        from cuttings.capture import headline
        self.load(CLUTTER_PAGE)
        parts = self.browser.execute_script(headline.HEADLINE_JS)
        dek = self.browser.execute_script("const r = document.querySelector('.article-standfirst').getBoundingClientRect();"
                                          "return r.right + scrollX;")
        # the standfirst is wider than the headline: its words are inside the crop, not cut at the right edge
        self.assertGreaterEqual(parts['clip']['x'] + parts['clip']['width'], dek - 30)
        self.browser.execute_script(headline.HIDE_CLUTTER_JS, parts['clip'])
        clip, tidy = clean_crops.tidy_crop(self.browser, parts['clip'])
        self.assertEqual(tidy['crossing'], 0)
        meta = metadata.page_meta(self.browser)
        fields = metadata.source_fields(meta, 'https://www.example.com/a')
        self.assertEqual(fields['source_tag'], 'The Daily Example \u00b7 20 Nov 2026')
        self.assertEqual(fields['author'], 'Ana Ruiz')

    def test_post_on_a_profile_by_words_and_by_date(self):
        from cuttings.capture.posts.scripts import FIND_POST_JS
        from cuttings.capture.posts.scripts import SHORTENED_POSTS_JS
        from cuttings.capture.posts.client import PageCapture
        self.load(FEED_PAGE)
        find = lambda words, day: self.browser.execute_script(FIND_POST_JS, 'article', words, day, PageCapture.day_forms(day))
        marked = lambda: self.browser.execute_script("return document.querySelector('[data-cuttings-post]').id")
        self.assertTrue(find('kind of cool when that works', ''))
        self.assertEqual(marked(), 'p2')                          # not the latest post
        self.assertTrue(find('', '2026-11-19'))                   # the date only as text: "19 Nov"
        self.assertEqual(marked(), 'p2')
        self.assertTrue(find('', '2026-11-08'))                   # or in <time datetime>
        self.assertEqual(marked(), 'p3')
        self.assertFalse(find('never written', ''))
        self.assertFalse(find('Kind of cool', '2026-11-21'))      # the words, but not on that day
        self.assertEqual(self.browser.execute_script(SHORTENED_POSTS_JS, 'article', '', []), [])  # data: page has no host links

    def test_sign_in_gate_is_named(self):
        self.load(GATED_PAGE)
        text = self.browser.execute_script('return document.body.innerText')
        self.assertEqual(blocking.signin_gate_reason(text),
                         'the page shows a sign-in gate (a free account is asked for to read on)')
        # the rest of the article is in the page but not shown: not found on the page, so the tool names the gate
        found = self.browser.execute_script(page_scripts.FIND_QUOTE_JS, 'Its shares jumped by 17% on Thursday')
        self.assertFalse(found['found'])

    def test_the_article_copy_leaves_out_consent_panels_and_the_page_keeps_them(self):
        self.load('<div id="onetrust-consent-sdk" style="display:none"><p>This Cookie Notice explains...</p></div>'
                  '<article><p>The story itself.</p></article>')
        copy = browsing.article_html(self.browser)
        self.assertNotIn('Cookie Notice', copy)
        self.assertIn('The story itself.', copy)
        self.assertTrue(self.browser.execute_script("return !!document.getElementById('onetrust-consent-sdk')"))

    def test_a_redirect_notice_names_its_address(self):
        self.load('<title>Redirect Notice</title><p>The previous page is sending you to '
                  '<a href="https://outlet.example/story">https://outlet.example/story</a>.</p>'
                  '<a href="https://www.google.com/">Google</a>')
        shown = self.browser.execute_script('return ' + google_links.NOTICE_JS.strip())
        self.assertEqual((shown['notice'], shown['address']), (True, 'https://outlet.example/story'))

    def test_bars_over_a_post_are_hidden_for_its_capture_only(self):
        from cuttings.capture.posts import scripts as post_scripts
        self.load('<div id="bar" style="position:fixed;bottom:0;height:80px;width:100%">Log in or sign up</div>'
                  '<article id="post" style="height:3000px"><div id="inner" style="position:sticky;top:0">Post</div></article>')
        self.assertEqual(self.browser.execute_script(post_scripts.HIDE_LAYERS_JS, '#post'), 1)
        self.assertEqual(self.browser.execute_script("return document.getElementById('bar').style.visibility"), 'hidden')
        self.assertEqual(self.browser.execute_script("return document.getElementById('inner').style.visibility"), '')
        self.browser.execute_script(post_scripts.SHOW_LAYERS_JS)
        self.assertEqual(self.browser.execute_script("return document.getElementById('bar').style.visibility"), '')


if __name__ == '__main__':
    unittest.main()
