"""Replace the plain background of a lab-style leaf photo with natural clutter (training augmentation only).

Nearly 90% of the training photos come from sources that show one leaf on a uniform surface (grey concrete, black cloth, a white
sheet). A network can then read the crop and the source from the surface, and fails on photos with soil, hands and
other leaves (PlantDoc field test, ml/results/CNN_TRAINING_LOG.md section 15). `LabBackgroundSwap` finds the leaf by
its colour difference from the photo's own border, keeps it, and puts a random background behind it.

A photo is left unchanged whenever the border is not uniform or the mask looks wrong, so real clutter is never
"segmented". Backgrounds come from a `BackgroundBank`: crops of photos given to it (training split only), mostly
strongly blurred so no leaf is recognisable, plus soil-like noise textures. Needs numpy, scipy and Pillow.
"""
from __future__ import annotations
import random
import numpy as np
from PIL import Image, ImageFilter
from scipy import ndimage

WORK = 320          # the mask is computed at this long side, then scaled up
BAND = 0.06         # border band, as a share of the short side
UNIFORM_SHARE = 0.65  # share of border pixels that must be close to the border median
UNIFORM_DIST = 28.0
MIN_LEAF, MAX_LEAF = 0.06, 0.90


def _features(rgb: np.ndarray) -> np.ndarray:
    """YCbCr-like features, luminance down-weighted so shadows and exposure matter less than colour."""
    r, g, b = rgb[..., 0], rgb[..., 1], rgb[..., 2]
    y = 0.299 * r + 0.587 * g + 0.114 * b
    cb = 0.5 * (b - y) / 0.436 * 0.5
    cr = 0.5 * (r - y) / 0.615 * 0.5
    return np.stack([0.55 * y, 1.6 * cb, 1.6 * cr], axis=-1)


def _otsu(values: np.ndarray, low: float, high: float) -> float:
    hist, edges = np.histogram(values, bins=64, range=(0, max(float(values.max()), 1.0)))
    centers = (edges[:-1] + edges[1:]) / 2
    weight = hist.astype(float)
    w0 = np.cumsum(weight)
    w1 = weight.sum() - w0
    m0 = np.cumsum(weight * centers) / np.maximum(w0, 1)
    m1 = (np.sum(weight * centers) - np.cumsum(weight * centers)) / np.maximum(w1, 1)
    between = w0 * w1 * (m0 - m1) ** 2
    return float(np.clip(centers[int(between.argmax())], low, high))


def leaf_mask(image: Image.Image) -> np.ndarray | None:
    """Soft mask (float 0..1, image size) of the leaf, or None when the photo does not look like a leaf on a plain surface."""
    width, height = image.size
    scale = WORK / max(width, height)
    small = image.resize((max(8, round(width * scale)), max(8, round(height * scale))), Image.Resampling.BILINEAR)
    rgb = np.asarray(small, dtype=np.float32)
    feat = _features(rgb)
    h, w = feat.shape[:2]
    band = max(2, int(BAND * min(h, w)))
    border = np.concatenate([feat[:band].reshape(-1, 3), feat[-band:].reshape(-1, 3),
                             feat[band:-band, :band].reshape(-1, 3), feat[band:-band, -band:].reshape(-1, 3)])
    background = np.median(border, axis=0)
    if (np.linalg.norm(border - background, axis=1) < UNIFORM_DIST).mean() < UNIFORM_SHARE:
        return None
    distance = np.linalg.norm(feat - background, axis=-1)
    distance = ndimage.gaussian_filter(distance, 1.0)
    high = _otsu(distance, 14.0, 60.0)
    # Hysteresis: a pixel joins the leaf when it is above the low threshold and connected to a sure leaf pixel. This
    # keeps pale or brown diseased tissue that is close to the surface colour but touches healthy leaf.
    low = 0.45 * high
    labels, count = ndimage.label(distance > low)
    if count == 0:
        return None
    sure = np.unique(labels[distance > high])
    mask = np.isin(labels, sure[sure > 0])
    mask = ndimage.binary_opening(mask, iterations=2)
    labels, count = ndimage.label(mask)
    if count == 0:
        return None
    sizes = ndimage.sum(mask, labels, range(1, count + 1))
    keep = np.zeros(count + 1, dtype=bool)
    keep[1:] = sizes >= 0.15 * sizes.max()  # the leaf, and its big pieces; not specks of dirt
    mask = keep[labels]
    mask = ndimage.binary_closing(mask, structure=ndimage.generate_binary_structure(2, 1), iterations=9)
    mask = ndimage.binary_fill_holes(mask)
    share = mask.mean()
    if not MIN_LEAF <= share <= MAX_LEAF:
        return None
    soft = ndimage.gaussian_filter(mask.astype(np.float32), 1.2)
    return np.asarray(Image.fromarray((soft * 255).astype(np.uint8)).resize((width, height), Image.Resampling.BILINEAR),
                      dtype=np.float32) / 255.0


class BackgroundBank:
    """A few hundred background tiles built once from the given image paths (use training-split photos only)."""

    def __init__(self, paths: list[str], size: int = 256, count: int = 300, seed: int = 0):
        rng = random.Random(seed)
        self.size = size
        self.tiles: list[np.ndarray] = []
        chosen = rng.sample(paths, min(count, len(paths)))
        for path in chosen:
            try:
                with Image.open(path) as im:
                    im.draft("RGB", (size * 2, size * 2))
                    im = im.convert("RGB")
            except Exception:
                continue
            w, h = im.size
            side = rng.randint(max(24, min(w, h) // 8), max(25, min(w, h)))  # small crops are zoomed in: bokeh
            x, y = rng.randint(0, w - side), rng.randint(0, h - side)
            tile = im.crop((x, y, x + side, y + side)).resize((size, size), Image.Resampling.BICUBIC)
            tile = tile.filter(ImageFilter.GaussianBlur(rng.choice([6, 10, 16, 24])))  # no object stays recognisable
            self.tiles.append(np.asarray(tile, dtype=np.uint8))
        self.noise_rng = np.random.default_rng(seed)

    def soil(self, rng: random.Random) -> np.ndarray:
        """Soil/ground-like texture: smoothed noise at two scales, brown to grey-green."""
        n = self.size
        g = np.random.default_rng(rng.getrandbits(32))
        low = ndimage.gaussian_filter(g.standard_normal((n, n)), 18)
        mid = ndimage.gaussian_filter(g.standard_normal((n, n)), 4)
        field = 0.7 * low / (low.std() + 1e-6) + 0.5 * mid / (mid.std() + 1e-6)
        base = np.array(rng.choice([(110, 85, 60), (70, 55, 40), (150, 125, 95), (95, 100, 70), (120, 120, 105), (60, 75, 45)]),
                        dtype=np.float32) * rng.uniform(0.8, 1.2)
        out = base + field[..., None] * np.array([26, 22, 18], dtype=np.float32)  # same texture in all channels: no odd hues
        return np.clip(out, 0, 255).astype(np.uint8)

    def sample(self, rng: random.Random) -> np.ndarray:
        if not self.tiles or rng.random() < 0.2:
            return self.soil(rng)
        tile = self.tiles[rng.randrange(len(self.tiles))]
        if rng.random() < 0.5:
            tile = tile[:, ::-1]
        if rng.random() < 0.5:
            tile = tile[::-1]
        return tile


class LabBackgroundSwap:
    """Callable on a PIL image: with probability p, put a random background behind the leaf."""

    def __init__(self, bank: BackgroundBank, p: float = 0.7):
        self.bank, self.p = bank, p

    def __call__(self, image: Image.Image, rng: random.Random | None = None) -> Image.Image:
        rng = rng or random
        if rng.random() >= self.p:
            return image
        mask = leaf_mask(image)
        if mask is None:
            return image
        background = Image.fromarray(np.ascontiguousarray(self.bank.sample(rng))).resize(image.size, Image.Resampling.BICUBIC)
        if rng.random() < 0.5:  # a random brightness for the new surface, so it is not always mid-tone
            factor = rng.uniform(0.6, 1.3)
            background = Image.fromarray(np.clip(np.asarray(background, dtype=np.float32) * factor, 0, 255).astype(np.uint8))
        out = mask[..., None] * np.asarray(image, dtype=np.float32) + (1 - mask[..., None]) * np.asarray(background, dtype=np.float32)
        return Image.fromarray(np.clip(out, 0, 255).astype(np.uint8))
