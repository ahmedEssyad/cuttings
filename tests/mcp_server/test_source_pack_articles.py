"""source_pack with an article: its sections, the things named for each, and what a first real article got wrong."""

import os
from unittest import mock

import pytest

pytest.importorskip('mcp')

from mcp.server.mcpserver.exceptions import ToolError  # noqa: E402

from cuttings.mcp_server import browsing, line_reports, pack_pictures, pack_store, pack_text, profiles  # noqa: E402
from cuttings.mcp_server.tools import commons, official, profile, search  # noqa: E402
from cuttings.mcp_server.tools.source_pack import source_pack  # noqa: E402
from tests.mcp_server import test_source_pack  # noqa: E402
from tests.support import SessionTest  # noqa: E402

LONG = 'The club opened its new stadium to the public after years of work and many delays in the city centre, and officials said so.'
ARTICLE = '\n\n'.join(['News - sport', 'The stadium that took ten years', LONG, LONG, 'Who paid for it?', LONG, LONG, LONG, LONG,
                       'An empty heading', 'What comes next', LONG, '#sport #news'])


class TestText:

    def test_an_article_is_read_by_sections(self):
        read = pack_text.read(ARTICLE)
        assert (read.kind, read.title) == ('article', 'The stadium that took ten years')
        assert [(i['title'], i['shots'], i['text'].count('\n') + 1) for i in read.items] == [
            (None, 1, 2), ('Who paid for it?', 2, 4), ('What comes next', 1, 1)]
        assert read.left_out == ['News - sport', 'An empty heading', '#sport #news']

    def test_the_first_section_keeps_its_heading_below_a_byline(self):
        """Live: "# title / By ... / ## heading / text" lost the first heading, left out with the byline."""
        read = pack_text.read('\n\n'.join(['# The stadium that took ten years', 'By the desk', '## Opening day', LONG,
                                           '## What comes next', LONG]), 'article')
        assert (read.title, [i['title'] for i in read.items], read.left_out) == (
            'The stadium that took ten years', ['Opening day', 'What comes next'], ['By the desk'])

    def test_a_script_stays_line_by_line(self):
        read = pack_text.read('Madrid won.\nNobody expected it, not even the coach who had already left.\n#football')
        assert (read.kind, [i['text'][:6] for i in read.items], read.left_out) == ('script', ['Madrid', 'Nobody'], ['#football'])
        assert pack_text.read(ARTICLE, 'script').kind == 'script'

    def test_an_article_without_headings_is_cut_in_parts(self):
        read = pack_text.read('\n'.join([LONG] * 10))
        assert read.kind == 'article' and len(read.items) == 2


class TestArticle(test_source_pack.PackTest):

    def search(self, pictures, google=(), free=(), text=ARTICLE):
        """Name things for the sections, with what Google and Commons answer: records, or an error."""
        def answer(found):
            def asked(*_, **__):
                if isinstance(found, Exception):
                    raise found
                return ['found\n' + '\n'.join('%s  10x10' % r['id'] for r in found)]
            return asked
        source_pack('start', script=text, background=False)     # a job would still hold the pack below
        with mock.patch.object(search, 'search_images', side_effect=answer(google)) as web, \
                mock.patch.object(commons, 'search_commons', side_effect=answer(free)) as wiki:
            said = source_pack('start', pictures=pictures, background=False)
        return said, [c.args[0] for c in web.call_args_list], [c.args[0] for c in wiki.call_args_list]

    def every(self, thing):
        return {str(n): [thing] for n in (1, 2, 3)}

    def test_nothing_is_searched_before_the_things_to_show_are_named(self):
        said = source_pack('start', script=ARTICLE)
        for part in ('Read as an article', 'Left out: News - sport', '2. Who paid for it?', 'Not searched yet'):
            self.assertIn(part, said)
        said = source_pack('start', pictures={'1': ['new stadium']})
        self.assertIn('Not searched yet', said)          # sections 2 and 3
        with self.assertRaisesRegex(ToolError, 'lines 1 to 3'):
            source_pack('start', pictures={'9': ['x']})

    def test_the_things_are_searched_as_written_and_once(self):
        photo = self.found('The new stadium of the club')
        _, web, wiki = self.search(self.every('new stadium'), [photo])
        self.assertEqual((web, wiki), (['new stadium'], ['new stadium']))
        self.assertEqual(self.search(self.every('new stadium'), [photo])[1:], ([], []))
        self.assertEqual(self.search({'2': ['stadium opening']}, [photo])[1], ['stadium opening'])

    def test_what_fits_nothing_is_never_suggested(self):
        self.search(self.every('new stadium'), [self.found('Business card design')])
        text = source_pack('show', open=False)
        self.assertNotIn('suggested', text)
        self.assertIn('nothing found fits', text)

    def test_commons_too_busy_is_asked_once_more_at_the_end(self):
        busy = ToolError('it is too busy now')
        things = {str(n): ['stadium %d' % n] for n in (1, 2, 3)}
        said, web, wiki = self.search(things, [self.found('stadium')], busy)
        self.assertEqual((web, wiki), (['stadium 1', 'stadium 2', 'stadium 3'], ['stadium 1', 'stadium 1']))
        self.assertIn('1. 1 found - not finished: it is too busy now', said)
        with mock.patch.object(search, 'search_images') as again, \
                mock.patch.object(commons, 'search_commons', return_value=['nothing']) as free:
            source_pack('start', background=False)
        self.assertEqual((again.call_count, free.call_count), (0, 3))      # Google's answers were kept

    def test_the_page_and_the_pack_have_sections_captions_and_small_pictures(self):
        photo = self.found('The new stadium of the club')
        self.search(self.every('new stadium'), [photo])
        with self.assertRaisesRegex(ToolError, 'one for each'):
            source_pack('choose', line=2, use=[photo['id']], captions=['a', 'b'])
        source_pack('choose', line=2, use=[photo['id']], captions=['The new stadium, 2026.'])
        source_pack('build', background=False)
        self.session.change_manifest(lambda every: [dict(e, width=320) for e in every])
        source_pack('build', background=False)
        folder = os.path.join(self.base, 'source-pack')
        with open(os.path.join(folder, 'index.html'), encoding='utf-8') as f:
            page = f.read()
        for part in ('The stadium that took ten years</h1>', 'Section 2', 'Who paid for it?</h2>', 'The new stadium, 2026.',
                     '320 pixels wide'):
            self.assertIn(part, page)

    def test_a_section_says_when_its_picture_is_not_confirmed(self):
        self.search(self.every('new stadium'), [self.found('Something else')])
        other = self.found('Something else entirely')
        pack_store.change(lambda pack: pack['lines'][2].update(chosen=[other['id']]))
        source_pack('build', background=False)
        self.assertIn('not confirmed that a shot shows new stadium', source_pack('show', open=False))
        source_pack('choose', line=3, use=[other['id']])         # someone looked
        self.assertNotIn('not confirmed', source_pack('show', open=False))

    def test_the_site_of_a_named_entity_is_asked_too(self):
        club = dict(test_source_pack.CLUB, domains=['realmadrid.com'])
        self.write('profile.json', {'entities': [club]})
        with mock.patch.object(official, 'official_media', return_value=['nothing']) as own:
            self.search(self.every('new stadium'), text=ARTICLE.replace('The club', 'Real Madrid'))
        self.assertEqual(own.call_count, 1)


class TestPictures(SessionTest):

    def test_a_caption_must_name_most_of_the_thing(self):
        for title, fits in (('وزارة النفط: تشغيل مصفاة انواذيبو', True), ('نادي نواذيبو', False), ('Old raffinerie of Nouadhibou', True)):
            self.assertEqual(bool(pack_pictures.fit({'title': title}, ['مصفاة نواذيبو', 'raffinerie Nouadhibou'])), fits, title)
        self.assertEqual(line_reports.matched({'title': 'سوق انواكشوط'}, ['نواكشوط']), 1)

    def test_a_crop_is_the_same_photo(self):
        import random
        from PIL import Image, ImageDraw
        paths = [os.path.join(self.session.project_dir(), n) for n in ('whole.png', 'crop.png', 'other.png')]
        for path, seed in ((paths[0], 1), (paths[2], 2)):
            picture, dice = Image.new('RGB', (480, 360), 'white'), random.Random(seed)
            for _ in range(120):
                x, y = dice.randrange(480), dice.randrange(360)
                ImageDraw.Draw(picture).rectangle((x, y, x + dice.randrange(8, 60), y + dice.randrange(8, 60)),
                                                  fill=tuple(dice.randrange(256) for _ in range(3)))
            picture.save(path)
        with Image.open(paths[0]) as whole:
            whole.crop((100, 60, 420, 330)).save(paths[1])
        self.assertTrue(pack_pictures.same_photo(paths[0], paths[1]))
        self.assertFalse(pack_pictures.same_photo(paths[0], paths[2]))
        self.assertFalse(pack_pictures.same_photo(paths[0], None))

    def test_things_take_turns(self):
        self.assertEqual(pack_pictures.in_turns(['a', 'b', 'c'], {'a': 1, 'b': 1, 'c': 2}), ['a', 'c', 'b'])


class TestDoubtfulWikidata(SessionTest):

    def add(self, **more):
        village = {'id': 'Q9', 'labels': {'en': {'value': 'Somir'}}, 'descriptions': {'en': {'value': 'village in Indonesia'}}}

        def fetch(url, limit=None):
            return {'search': [{'id': 'Q9', 'label': 'Somir'}]} if 'wbsearchentities' in url else {'entities': {'Q9': village}}
        with mock.patch.object(browsing, 'fetch_json', side_effect=fetch):
            return profile.profile('add_entity', name='SOMIR', **more), profiles.read_profile()['entities'][0]

    def test_a_namesake_is_not_taken_for_the_company(self):
        said, saved = self.add(aliases=['سومير'])
        self.assertIn('village in Indonesia": not used', said)
        self.assertEqual((saved['wikidata'], saved['aliases'], saved['not_on_wikidata']), (None, ['سومير'], True))

    def test_what_was_matched_is_said(self):
        self.assertIn('Somir, village in Indonesia - not it?', self.add()[0])
        self.assertEqual(self.add(aliases=['سومير'], wikidata_id='Q9')[1]['wikidata'], 'Q9')
