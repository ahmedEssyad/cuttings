"""One origin verdict from the copies of a picture; larger copies only when their detail was checked."""
import unittest

import pytest

pytest.importorskip('cv2')

from cuttings.research import provenance  # noqa: E402

AMD = [{'name': 'AMD', 'aliases': ['Advanced Micro Devices'], 'domains': ['amd.com']}]


def copy(title, site, date=None, size=(1200, 675), **match):
    return {'title': title, 'site': site, 'date': date, 'width': size[0], 'height': size[1],
            'match': dict({'kind': 'same', 'covers': 1.0, 'extra': 0.0}, **match)}


def verdict(cards, entities=AMD, source=None, story='2026-11-05'):
    return provenance.summary(cards, (1200, 675), story, entities, source)['origin']


class TestOrigin(unittest.TestCase):

    def test_the_subjects_own_site_is_the_origin_not_a_later_or_larger_copy(self):
        blog = copy('AMD blog', 'AMD', '2023-07-19')
        late = copy('Roundup', 'Tech Site', '2026-11-18', size=(3840, 2160))       # after the story, the largest
        found = provenance.summary([late, blog], (1200, 675), '2026-11-05', AMD)
        self.assertIs(found['origin']['card'], blog)
        self.assertEqual((found['origin']['kind'], found['origin']['confidence'], found['older']), ('own', 'likely', 1205))
        lines = provenance.report(found, '2026-11-05')
        self.assertEqual(len([line for line in lines if line.startswith('Origin')]), 1)
        self.assertNotIn('Roundup', ' '.join(line for line in lines if line.startswith('Origin')))

    def test_a_third_party_social_post_is_not_the_origin_of_the_subjects_picture(self):
        own = copy('AMD Instinct MI430X', 'AMD', '2026-05-06')
        post = copy('IEI on Instagram: "our new board"', 'Instagram', '2026-08-23', size=(2400, 1350))
        self.assertIs(verdict([post, own])['card'], own)
        # with no profile, the earliest dated copy is only a possible origin
        found = verdict([post, own], entities=[])
        self.assertEqual((found['card'], found['kind'], found['confidence']), (own, 'earliest', 'possible'))
        alone = verdict([post], entities=[])
        self.assertIn('a social post: it may be a repost', alone['reasons'])
        self.assertEqual(provenance.owner(copy('AMD on Instagram: "Helios"', 'Instagram'), AMD), 'AMD')

    def test_the_address_decides_whose_site_it_is(self):
        fan = dict(copy('AMD news', 'AMD', '2026-05-06'), address='https://amd-fans.example/post')
        self.assertIsNone(provenance.owner(fan, AMD))
        newsroom = dict(copy('Press kit', 'Newsroom', '2026-05-06'), address='https://ir.amd.com/kit')
        self.assertEqual(provenance.owner(newsroom, AMD), 'AMD')

    def test_own_copies_dated_after_the_earliest_are_not_the_origin(self):
        agency = copy('Chip plant', 'Reuters', '2019-03-01')
        own = copy('Our plant', 'AMD', '2026-10-01')
        found = verdict([own, agency])
        self.assertEqual((found['card'], found['kind']), (agency, 'agency'))
        # ours from the subject's own site, and no copy of its site among the results
        found = verdict([copy('Blog', 'Some Blog')], source='https://www.amd.com/en/newsroom/a.jpg')
        self.assertEqual((found['card'], found['kind'], found['owner']), (None, 'source', 'AMD'))

    def test_a_crop_of_ours_dates_the_picture_but_is_never_the_origin(self):
        crop = copy('Banner', 'Blog', '2015-01-21', size=(800, 400), kind='derived', covers=0.75)
        whole = copy('File page', 'Wikimedia Commons', size=(1280, 853))
        found = provenance.summary([crop, whole], (1280, 853), '2026-11-20')
        self.assertIs(found['earliest'], crop)
        self.assertEqual((found['origin']['card'], found['origin']['confidence']), (whole, 'possible'))
        self.assertIsNone(verdict([crop], entities=[]))
        self.assertIn('Origin: not identified', ' '.join(provenance.report(provenance.summary([crop], (1280, 853)))))

    def test_agency_names_are_whole_words(self):
        for site, kind in (('Fire Department', None), ('Nepal Times', None), ('EPA-EFE', 'agency'), ('AFP', 'agency')):
            found = verdict([copy('Ants', site)], entities=[])
            self.assertEqual(found and found['kind'], kind, site)


class TestReport(unittest.TestCase):

    def test_unfetched_thumbnails_are_not_called_similar(self):
        cards = [{'title': 'A', 'match': {'kind': 'same', 'extra': 0}}, {'title': 'B', 'match': {'kind': 'not checked'}},
                 {'title': 'C', 'match': {'kind': 'different'}}]
        line = provenance.report(provenance.summary(cards, (100, 100)))[0]
        self.assertEqual(line, 'Copies: 1 of 3 results checked are this picture '
                               '(1 only similar; 1 not compared: thumbnail not fetched).')

    def test_no_dates_and_no_story_date(self):
        found = provenance.summary([copy('A', 'S', size=(100, 100))], (100, 100))
        self.assertEqual((found['earliest'], found['larger'], found['older']), (None, None, None))
        self.assertIn('No copy has a date on Google.', provenance.report(found))

    def test_a_larger_copy_is_only_larger_once_its_detail_was_checked(self):
        big = copy('4K wallpaper', 'microprocessorreport.com', size=(3840, 2160))
        lines = provenance.report(provenance.summary([big], (1920, 1080)))
        self.assertTrue(any(line.startswith('Possibly larger, not verified (not fetched)') for line in lines))
        big['detail'] = {'verdict': 'enlarged', 'times': 2.0}
        found = provenance.summary([big], (1920, 1080))
        self.assertIsNone(found['larger'])
        self.assertIn('Same picture, enlarged: 4K wallpaper', ' '.join(provenance.report(found)))
        big['detail'] = {'verdict': 'more detail', 'times': 2.0, 'id': 'img-9', 'picture': 'https://m.example/a.jpg'}
        found = provenance.summary([big], (1920, 1080))
        self.assertIn("more detail than ours, 2.0 times our side): 4K wallpaper", ' '.join(provenance.report(found)))
        self.assertIn("download(['img-9'])", ' '.join(provenance.report(found)))
        self.assertEqual(provenance.record(found)['larger']['id'], 'img-9')
        # a copy 1.2 times our side is too close to tell: never a candidate
        self.assertEqual(provenance.summary([copy('A', 'S', size=(2300, 1294))], (1920, 1080))['unverified'], [])

    def test_borders_are_not_more_of_the_picture(self):
        framed = copy('Framed', 'electronics-journal', size=(870, 560), kind='derived', extra=0.2, borders=True)
        found = provenance.summary([framed], (1200, 675), None, AMD, 'https://www.amd.com/a.jpg')
        text = ' '.join(provenance.report(found))
        self.assertEqual((found['shows_more'], provenance.record(found)['ours_cropped']), ([], False))
        self.assertIn('1 copy add borders or a frame around it', text)
        self.assertNotIn('cropped', text)
        wider = copy('Wider', 'Blog', size=(1600, 1200), kind='derived', extra=0.3)
        official = ' '.join(provenance.report(provenance.summary([wider], (1200, 675), None, AMD, 'https://www.amd.com/a.jpg')))
        self.assertIn('Another framing: Wider', official)
        self.assertIn('Ours may be cropped: Wider', ' '.join(provenance.report(provenance.summary([wider], (1200, 675)))))
