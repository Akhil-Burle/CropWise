import random
import sys
import unittest
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw

ML = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ML))
from src.models.cnn.background import BackgroundBank, LabBackgroundSwap, leaf_mask  # noqa: E402


def lab_photo(size=240, surface=(128, 128, 134)):
    image = Image.new("RGB", (size, size), surface)
    draw = ImageDraw.Draw(image)
    draw.ellipse((60, 40, 180, 200), fill=(40, 120, 40))       # leaf
    draw.ellipse((105, 90, 125, 110), fill=(110, 70, 40))      # a brown lesion inside it
    return image


def clutter(size=240, seed=0):
    rng = np.random.default_rng(seed)
    return Image.fromarray(rng.integers(0, 255, (size, size, 3), dtype=np.uint8))


class MaskTests(unittest.TestCase):
    def test_leaf_on_a_plain_surface_is_found(self):
        mask = leaf_mask(lab_photo())
        self.assertIsNotNone(mask)
        self.assertEqual(mask.shape, (240, 240))
        self.assertGreater(mask[120, 120], 0.9)      # leaf centre
        self.assertGreater(mask[100, 115], 0.9)      # the lesion is kept, not cut out
        self.assertLess(mask[5, 5], 0.1)             # surface corner

    def test_cluttered_photo_is_left_alone(self):
        self.assertIsNone(leaf_mask(clutter()))

    def test_empty_surface_is_left_alone(self):
        self.assertIsNone(leaf_mask(Image.new("RGB", (200, 200), (120, 120, 120))))


class SwapTests(unittest.TestCase):
    def setUp(self):
        self.bank = BackgroundBank([], seed=0)  # no photos: soil textures only

    def test_background_changes_and_leaf_stays(self):
        out = LabBackgroundSwap(self.bank, p=1.0)(lab_photo(), random.Random(1))
        a, b = np.asarray(lab_photo(), dtype=int), np.asarray(out, dtype=int)
        self.assertEqual(out.size, (240, 240))
        self.assertLess(np.abs(a[120, 120] - b[120, 120]).max(), 6)
        self.assertGreater(np.abs(a[5, 5] - b[5, 5]).max(), 5)

    def test_probability_zero_and_clutter_return_the_same_image(self):
        photo = lab_photo()
        self.assertIs(LabBackgroundSwap(self.bank, p=0.0)(photo, random.Random(1)), photo)
        noise = clutter()
        self.assertIs(LabBackgroundSwap(self.bank, p=1.0)(noise, random.Random(1)), noise)

    def test_bank_from_photos_makes_blurred_tiles(self):
        import tempfile
        with tempfile.TemporaryDirectory() as folder:
            paths = []
            for i in range(5):
                path = Path(folder) / f"{i}.jpg"
                clutter(seed=i).save(path)
                paths.append(str(path))
            bank = BackgroundBank(paths, size=64, count=5, seed=1)
            self.assertEqual(len(bank.tiles), 5)
            self.assertLess(bank.tiles[0].astype(float).std(), clutter().size and 60)  # blurred noise is far smoother


if __name__ == "__main__":
    unittest.main()
