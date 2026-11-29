"""Draw two illustrative pesticide pack labels for the demo of "Have a pesticide at home?".
They are drawings, not photos of real products, and carry no brand. Run once:
    ml/.venv/bin/python tools/demo/make_pack_labels.py
Writes tools/demo/photos/pack-mancozeb.jpg (a product the advice knows) and pack-endosulfan.jpg (a banned one).
"""
from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

OUT = Path(__file__).resolve().parent / "photos"
FONT_DIRS = ["/usr/share/fonts/truetype/dejavu", "/usr/share/fonts/TTF", "/usr/share/fonts/dejavu"]


def font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    name = "DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf"
    for d in FONT_DIRS:
        p = Path(d) / name
        if p.exists():
            return ImageFont.truetype(str(p), size)
    return ImageFont.load_default()


def label(path: Path, colour: tuple[int, int, int], kind: str, ingredient: str, lines: list[str], tox: tuple[int, int, int]) -> None:
    w, h = 900, 1200
    img = Image.new("RGB", (w, h), (235, 232, 222))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((60, 60, w - 60, h - 60), 40, fill=(250, 250, 246), outline=(120, 120, 110), width=4)
    d.rectangle((60, 100, w - 60, 300), fill=colour)
    d.text((w // 2, 170), "DEMO PACK", font=font(64, True), fill="white", anchor="mm")
    d.text((w // 2, 250), kind, font=font(40), fill="white", anchor="mm")
    d.text((w // 2, 420), ingredient, font=font(64, True), fill=(20, 20, 20), anchor="mm")
    y = 520
    for line in lines:
        d.text((120, y), line, font=font(34), fill=(50, 50, 50))
        y += 56
    # the CIB&RC toxicity triangle at the bottom
    d.polygon([(w // 2 - 150, h - 330), (w // 2 + 150, h - 330), (w // 2, h - 180)], fill=tox, outline="black")
    d.polygon([(w // 2 - 150, h - 330), (w // 2 + 150, h - 330), (w // 2, h - 480)], fill="white", outline="black")
    d.text((w // 2, h - 110), "Illustrative drawing for the CropWise demo", font=font(28), fill=(90, 90, 90), anchor="mm")
    img.save(path, quality=92)
    print("wrote", path)


if __name__ == "__main__":
    label(OUT / "pack-mancozeb.jpg", (40, 100, 60), "FUNGICIDE", "Mancozeb 75% WP",
          ["Wettable powder", "Net contents: 500 g", "Read the leaflet before use", "Keep away from children and food"], (46, 125, 50))
    label(OUT / "pack-endosulfan.jpg", (150, 40, 30), "INSECTICIDE", "Endosulfan 35% EC",
          ["Emulsifiable concentrate", "Net contents: 250 ml", "Read the leaflet before use", "Keep away from children and food"], (198, 40, 40))
