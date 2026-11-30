"""Where the model looked: a leaf photo with the model's evidence for its answer painted on it.

``heat`` is a Grad-CAM map over the model's view of the photo (a centre crop, see ml/cnn.py ``center_crop_box``). The
picture shows the whole photo, darkens what the model never sees (outside that crop), and paints the strongest
evidence yellow to red. It explains one answer; it is not a measurement of disease and it does not change the answer.
``focus_stats`` gives numbers about the map that ml/src/evaluation/attention_check.py tests against real errors.
"""
from __future__ import annotations

import io
from typing import Any

import numpy as np
from PIL import Image, ImageOps

MAX_SIDE = 720
DIM_OUTSIDE = 0.4
HEAT_FROM = 0.25  # below this share of the peak, nothing is painted
MAX_ALPHA = 0.7


def _colour(h: np.ndarray) -> np.ndarray:
    """Yellow at the lower end of what is painted, red at the peak."""
    t = np.clip((h - HEAT_FROM) / (1 - HEAT_FROM), 0, 1)[..., None]
    yellow, red = np.array([255, 214, 0], dtype=np.float32), np.array([220, 38, 38], dtype=np.float32)
    return yellow * (1 - t) + red * t


def compose(image: Image.Image, heat: np.ndarray, box: tuple[float, float, float, float]) -> bytes:
    photo = ImageOps.exif_transpose(image).convert("RGB")
    w, h = photo.size
    scale = min(1.0, MAX_SIDE / max(w, h))
    out_w, out_h = max(1, round(w * scale)), max(1, round(h * scale))
    base = np.asarray(photo.resize((out_w, out_h), Image.Resampling.LANCZOS), dtype=np.float32)
    x0, y0, x1, y1 = (round(v * scale) for v in box)
    x0, y0, x1, y1 = max(0, x0), max(0, y0), min(out_w, max(x0 + 1, x1)), min(out_h, max(y0 + 1, y1))
    seen = np.zeros((out_h, out_w), dtype=bool)
    seen[y0:y1, x0:x1] = True
    field = np.zeros((out_h, out_w), dtype=np.float32)
    patch = Image.fromarray((np.clip(heat, 0, 1) * 255).astype(np.uint8)).resize((x1 - x0, y1 - y0), Image.Resampling.BILINEAR)
    field[y0:y1, x0:x1] = np.asarray(patch, dtype=np.float32) / 255
    alpha = np.clip((field - HEAT_FROM) / (1 - HEAT_FROM), 0, 1)[..., None] * MAX_ALPHA
    shaded = np.where(seen[..., None], base, base * DIM_OUTSIDE)
    painted = shaded * (1 - alpha) + _colour(field) * alpha
    buf = io.BytesIO()
    Image.fromarray(np.clip(painted, 0, 255).astype(np.uint8)).save(buf, format="JPEG", quality=86)
    return buf.getvalue()


def focus_stats(image: Image.Image, heat: np.ndarray, box: tuple[float, float, float, float]) -> dict[str, float]:
    """Numbers about one map, all in [0, 1]:
    concentration  share of the attention that lies on the strongest 20% of the view (1 = a few spots, 0.2 = spread flat)
    on_plant       share of the attention that lies on pixels that are not plain background (see ``plant_mask``)
    edge           share of the attention in the outer 15% frame of the view
    """
    photo = ImageOps.exif_transpose(image).convert("RGB")
    view = photo.crop(tuple(round(v) for v in box)).resize(heat.shape[::-1], Image.Resampling.BILINEAR)
    total = float(heat.sum())
    if total <= 0:
        return {"concentration": 0.0, "on_plant": 0.0, "edge": 0.0}
    flat = np.sort(heat.ravel())[::-1]
    mask = plant_mask(np.asarray(view))
    m = max(1, int(heat.shape[0] * 0.15))
    inner = np.zeros(heat.shape, dtype=bool)
    inner[m:-m, m:-m] = True
    return {
        "concentration": float(flat[: max(1, int(flat.size * 0.2))].sum() / total),
        "on_plant": float(heat[mask].sum() / total),
        "edge": float(heat[~inner].sum() / total),
    }


def plant_mask(rgb: np.ndarray) -> np.ndarray:
    """True for pixels that look like plant tissue or a lesion on it, False for plain grey, white or black backgrounds
    (a table, paper, a shadow). Colour only: saturated pixels, or green-dominant ones. Soil, skin and a coloured wall
    count as plant here, so this can only under-report background."""
    x = rgb.astype(np.float32) / 255
    mx, mn = x.max(axis=-1), x.min(axis=-1)
    sat = np.where(mx > 0, (mx - mn) / np.maximum(mx, 1e-6), 0)
    green = x[..., 1] > np.maximum(x[..., 0], x[..., 2]) * 1.02
    return (sat > 0.22) | green


def label_of(diagnosis: dict[str, Any]) -> str:
    """The class label the answer was made for: 'tomato__leaf__early_blight', or '...__healthy'."""
    crop = diagnosis["cropId"]
    disease = diagnosis.get("diseaseId")
    if diagnosis.get("isHealthy") or not disease:
        return f"{crop}__leaf__healthy"
    return f"{crop}__leaf__{disease[len(crop) + 1:]}"
