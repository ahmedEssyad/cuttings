"""Copies of a picture are told apart from other pictures: resized, recompressed, mirrored, cropped."""
import io
import random
import unittest

import pytest

pytest.importorskip('cv2')
from PIL import Image, ImageDraw, ImageFilter, ImageOps  # noqa: E402

from cuttings.research import picture_match  # noqa: E402


def scene(seed, size=(900, 600)):
    """A picture with plenty of detail (shapes and texture), different for each seed."""
    rng = random.Random(seed)
    picture = Image.new('RGB', size, tuple(rng.randrange(256) for _ in range(3)))
    draw = ImageDraw.Draw(picture)
    for _ in range(160):
        x, y = rng.randrange(size[0]), rng.randrange(size[1])
        w, h = rng.randrange(10, 120), rng.randrange(10, 120)
        colour = tuple(rng.randrange(256) for _ in range(3))
        (draw.ellipse if rng.random() < 0.5 else draw.rectangle)((x, y, x + w, y + h), fill=colour)
    return picture.filter(ImageFilter.SMOOTH)


def jpeg(picture, quality):
    data = io.BytesIO()
    picture.save(data, 'JPEG', quality=quality)
    return Image.open(io.BytesIO(data.getvalue()))


class TestCompare(unittest.TestCase):

    def setUp(self):
        self.ours = scene(1)

    def test_thumbnail_of_the_same_picture(self):
        thumbnail = jpeg(self.ours.resize((250, 167)), 50)
        found = picture_match.compare(self.ours, thumbnail)
        self.assertEqual((found['kind'], found['mirrored']), ('same', False))

    def test_mirrored_copy(self):
        found = picture_match.compare(self.ours, jpeg(ImageOps.mirror(self.ours).resize((450, 300)), 70))
        self.assertEqual((found['kind'], found['mirrored']), ('same', True))

    def test_crop_of_ours(self):
        crop = self.ours.crop((200, 120, 700, 480))
        found = picture_match.compare(self.ours, jpeg(crop, 80))
        self.assertEqual(found['kind'], 'derived')
        self.assertLess(found['covers'], 0.5)
        self.assertLess(found['extra'], picture_match.SHOWS_MORE)

    def test_ours_cropped_from_a_larger_picture(self):
        larger = scene(1, size=(1400, 900))
        ours = larger.crop((300, 200, 1000, 700))
        found = picture_match.compare(ours, jpeg(larger.resize((700, 450)), 80))
        self.assertEqual(found['kind'], 'derived')
        self.assertGreater(found['extra'], picture_match.SHOWS_MORE)   # it shows more around ours
        self.assertGreater(found['covers'], 0.9)

    def test_other_picture(self):
        self.assertEqual(picture_match.compare(self.ours, scene(2))['kind'], 'different')


class TestBordersAndDetail(unittest.TestCase):

    def test_added_borders_are_not_more_picture(self):
        larger = scene(1, size=(1400, 900))
        ours = larger.crop((250, 150, 1150, 750))
        for pad, colour in ((60, (0, 0, 0)), (120, (255, 255, 255))):
            framed = Image.new('RGB', (900, 600 + 2 * pad), colour)
            framed.paste(ours, (0, pad))
            found = picture_match.compare(ours, jpeg(framed.resize((250, int(250 * framed.height / 900))), 60))
            self.assertEqual((found['kind'], found['borders']), ('derived', True), pad)
        wider = picture_match.compare(ours, jpeg(larger.resize((300, 193)), 60))
        self.assertEqual((wider['kind'], wider['borders']), ('derived', False))      # the picture goes on there

    def test_an_enlargement_holds_no_more_detail(self):
        from cuttings.research import picture_detail
        rng = random.Random(4)
        fine = Image.frombytes('L', (1600, 1200), bytes(rng.randrange(256) for _ in range(1600 * 1200)))
        real = Image.blend(scene(2, (1600, 1200)).convert('L'), fine.filter(ImageFilter.GaussianBlur(0.6)), 0.5)
        ours = real.resize((800, 600), Image.LANCZOS)
        self.assertEqual(picture_detail.more_detail(jpeg(real, 85), 2.0)['verdict'], 'more detail')
        for method in (Image.LANCZOS, Image.BICUBIC, Image.BILINEAR):
            enlarged = jpeg(ours.resize((1600, 1200), method), 85)
            self.assertEqual(picture_detail.more_detail(enlarged, 2.0)['verdict'], 'enlarged')
        sharpened = jpeg(ours.resize((1600, 1200), Image.LANCZOS).filter(ImageFilter.UnsharpMask(2, 150, 2)), 85)
        self.assertEqual(picture_detail.more_detail(sharpened, 2.0)['verdict'], 'enlarged')
        self.assertEqual(picture_detail.more_detail(real, 1.2)['verdict'], 'too close')
        self.assertEqual(picture_detail.more_detail(Image.new('L', (1600, 1200), 128), 2.0)['verdict'], 'unclear')
