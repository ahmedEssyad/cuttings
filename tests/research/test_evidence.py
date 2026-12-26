"""What pictures show: names, logos, text, dates, a line's evidence."""

import os
import shutil
import sys
import tempfile
import unittest

import pytest

from PIL import ImageFont, Image as PILImage, ImageDraw

pytest.importorskip('mcp')

from cuttings.research import asset_evidence, line_evidence, logo_match, ocr  # noqa: E402


INTEL = {'name': 'Intel', 'aliases': ['Intel Corporation', 'INTC'], 'domains': ['intel.com']}
NVIDIA = {'name': 'Nvidia', 'aliases': ['NVIDIA Corporation']}


# ------------------------------------------------------------------ what an asset shows
class TestNamesInPictures(unittest.TestCase):

    def test_reading_noise_after_a_name_still_counts(self):
        found = asset_evidence.found_in_picture
        self.assertEqual(found('INTEL® CORE i9', [INTEL]), {'Intel': 1})
        self.assertEqual(found('totels 4004 intelo 6 5', [INTEL]), {'Intel': 1})     # (R) read as "o"
        self.assertEqual(found('INTELB XEONR', [INTEL]), {'Intel': 1})
        self.assertEqual(found('inter alia; intelligence', [INTEL]), {})              # other words

    def test_other_brands_are_noticed_not_common_words(self):
        marks = asset_evidence.other_marks('GUNNIR intel ARC GUNNIR inkel ARC GUNNIR CORE DESKTOP ThinkPad', [INTEL])
        self.assertEqual(marks['GUNNIR'], 3)
        self.assertIn('THINKPAD', marks)
        self.assertNotIn('CORE', marks)
        self.assertNotIn('INTEL', marks)
        self.assertNotIn('ARC', marks)  # 3 letters: too short to be sure

    def test_metadata_never_includes_the_search_words(self):
        text = asset_evidence.metadata_text({'title': 'Graphics card review', 'query': 'Intel GPU',
                                       'page': 'https://x.com/reviews/gunnir-arc.html'})
        self.assertNotIn('Intel', text)
        self.assertIn('gunnir arc', text)


class TestJudge(unittest.TestCase):

    def judge(self, entity=INTEL, entities=(INTEL, NVIDIA), **signals):
        return asset_evidence.judge(entity, list(entities), signals)

    def test_logo_or_name_in_the_picture_is_specific(self):
        v = self.judge(logo={'Intel': 22})
        self.assertEqual((v['shows'], v['specificity'], v['confidence']), (True, 'specific', 'sure'))
        v = self.judge(picture_text={'Intel': 1}, exact_terms=['Core Ultra 9 285K'])
        self.assertEqual(v['specificity'], 'exact')

    def test_a_louder_other_brand_is_no(self):
        """The GUNNIR card: "intel ARC" is printed on it, GUNNIR three times."""
        v = self.judge(picture_text={'Intel': 1}, marks={'GUNNIR': 3})
        self.assertEqual((v['shows'], v['specificity'], v['confidence']), (False, 'related', 'likely'))
        self.assertTrue(any('a GUNNIR product' in r for r in v['reasons']))

    def test_the_makers_own_product_line_is_not_another_brand(self):
        v = self.judge(picture_text={'Intel': 3}, marks={'PENTIUM': 3})   # "intel pentium" x3
        self.assertEqual((v['shows'], v['specificity']), (True, 'specific'))

    def test_another_name_clearly_written_is_no(self):
        v = self.judge(metadata={'Intel': 1}, marks={'SAMSUNG': 1}, clear_marks=['SAMSUNG'])
        self.assertEqual((v['shows'], v['confidence']), (False, 'likely'))
        self.assertIn('the picture names SAMSUNG, not Intel', v['reasons'])
        v = self.judge(marks={'SAMSUNG': 1}, clear_marks=[])     # read once, unsure reading: still unknown
        self.assertIsNone(v['shows'])

    def test_capitals_under_a_caption_of_the_picture_are_names(self):
        """Commons "Intel HQ": the building's sign reads ROBERT N. NOYCE BUILDING."""
        v = self.judge(metadata={'Intel': 1}, describes=True, marks={'ROBERT': 1, 'NOYCE': 1},
                       clear_marks=['ROBERT', 'NOYCE'])
        self.assertEqual((v['shows'], v['specificity']), (True, 'specific'))

    def test_a_caption_of_the_picture_itself_is_likely(self):
        v = self.judge(metadata={'Intel': 1}, describes=True)
        self.assertEqual((v['shows'], v['specificity'], v['confidence']), (True, 'specific', 'likely'))

    def test_a_page_about_it_is_not_enough(self):
        v = self.judge(metadata={'Intel': 1})
        self.assertEqual((v['shows'], v['specificity'], v['confidence']), (None, 'related', 'unsure'))

    def test_nothing_is_unknown_and_another_listed_entity_is_no(self):
        v = self.judge()
        self.assertEqual((v['shows'], v['specificity'], v['confidence']), (None, 'generic', 'unsure'))
        v = self.judge(logo={'Nvidia': 30})
        self.assertEqual((v['shows'], v['confidence']), (False, 'sure'))
        self.assertIn('Nvidia', ' '.join(v['reasons']))

    def test_official_source_and_stock_sites(self):
        self.assertEqual(self.judge(official=['Intel'])['specificity'], 'specific')
        v = self.judge(metadata={'Intel': 1}, stock=True)
        self.assertEqual(v['specificity'], 'generic')

    def test_claudes_answer_wins(self):
        v = self.judge(picture_text={'Intel': 2}, model={'Intel': {'shows': False, 'specificity': 'generic',
                                                                   'note': 'a GUNNIR box'}})
        self.assertEqual((v['shows'], v['specificity'], v['confidence']), (False, 'generic', 'sure'))


class TestStockSitesAndDomains(unittest.TestCase):

    def test_domains_and_stock(self):
        self.assertTrue(asset_evidence.on_domain('https://newsroom.intel.com/a.jpg', ['intel.com']))
        self.assertFalse(asset_evidence.on_domain('https://notintel.com/a.jpg', ['intel.com']))
        self.assertTrue(asset_evidence.is_stock({'page': 'https://www.shutterstock.com/image-photo/123'}))


class TestLogoMatch(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp)
        font = ImageFont.load_default(size=120)
        logo = PILImage.new('RGBA', (520, 220), (0, 0, 0, 0))
        draw = ImageDraw.Draw(logo)
        draw.ellipse([4, 4, 516, 216], outline=(0, 104, 181, 255), width=12)
        draw.text((70, 35), 'intel', fill=(0, 104, 181, 255), font=font)
        self.logo = os.path.join(self.tmp, 'logo.png')
        logo.save(self.logo)
        import numpy as np
        rng = np.random.default_rng(1)
        noise = PILImage.fromarray(rng.integers(90, 200, (900, 1400, 3), dtype=np.uint8)).resize((1400, 900))
        self.photo = os.path.join(self.tmp, 'photo.jpg')
        noise.save(self.photo, quality=85)
        placed = noise.copy()
        mark = logo.resize((300, 127)).rotate(8, expand=True)
        placed.paste(mark, (600, 400), mark)
        self.with_logo = os.path.join(self.tmp, 'with_logo.jpg')
        placed.save(self.with_logo, quality=80)

    def test_found_when_there_and_not_otherwise(self):
        features = logo_match.logo_features(self.logo)
        self.assertGreaterEqual(logo_match.logo_inliers(self.with_logo, features), logo_match.MIN_LOGO_INLIERS)
        self.assertLess(logo_match.logo_inliers(self.photo, features), logo_match.MIN_LOGO_INLIERS)


@unittest.skipUnless(sys.platform == 'darwin' and shutil.which('swiftc'), 'the Mac text reader')
class TestMacTextReader(unittest.TestCase):

    def test_reads_text_in_a_picture(self):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp)
        picture = PILImage.new('RGB', (900, 200), 'white')
        ImageDraw.Draw(picture).text((30, 50), 'GUNNIR Arc A770 Photon', fill='black',
                                     font=ImageFont.load_default(size=48))
        path = os.path.join(tmp, 't.png')
        picture.save(path)
        found = ocr.read_text([path])
        self.assertIn('GUNNIR', ocr.picture_words(found[path]))


class TestDates(unittest.TestCase):

    def test_camera_date_then_published(self):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp)
        path = os.path.join(tmp, 'p.jpg')
        picture = PILImage.new('RGB', (10, 10))
        exif = picture.getexif()
        exif[306] = '2019:05:04 10:00:00'
        picture.save(path, exif=exif)
        self.assertEqual(line_evidence.asset_date({'type': 'image', 'published': '2026-01-01'}, path),
                         ('2019-05-04', 'taken (camera)'))
        self.assertEqual(line_evidence.asset_date({'type': 'video', 'upload_date': '20261030'}), ('2026-10-30', 'uploaded'))


class TestCheckLine(unittest.TestCase):

    def test_wrong_unsure_weak_and_date(self):
        no = {'shows': False, 'specificity': 'generic', 'confidence': 'sure', 'reasons': ['shows Nvidia'], 'others': []}
        unsure = {'shows': None, 'specificity': 'related', 'confidence': 'unsure', 'reasons': ['page only'], 'others': []}
        related = {'shows': True, 'specificity': 'related', 'confidence': 'unsure', 'reasons': ['GUNNIR louder'], 'others': []}
        ok = {'shows': True, 'specificity': 'specific', 'confidence': 'sure', 'reasons': ['logo'], 'others': []}
        assets = [('a', {'verdicts': {'Intel': no}}), ('b', {'verdicts': {'Intel': unsure}}),
                  ('c', {'verdicts': {'Intel': related}}), ('d', {'verdicts': {'Intel': ok}, 'date': '2019-05-04'}),
                  ('e', {'verdicts': {}})]
        problems = line_evidence.check_line('Intel fell 28% in 2026.', assets, [INTEL], 'specific')
        kinds = {(kind, text.split()[0]) for kind, text in problems}
        self.assertIn(('wrong', 'a'), kinds)
        self.assertIn(('unsure', 'b:'), kinds)
        self.assertIn(('weak', 'c'), kinds)
        self.assertIn(('date', 'd'), kinds)
        self.assertIn(('check', 'e:'), kinds)
