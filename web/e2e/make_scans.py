"""Image-only copies of the synthetic text fixtures, for the Docling end-to-end run.

Run once: python web/e2e/make_scans.py. Every name and number here is invented.
"""

import textwrap
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

FILES = Path(__file__).parent / "files"


def font() -> ImageFont.ImageFont:
    for name in ("arial.ttf", "DejaVuSans.ttf"):
        try:
            return ImageFont.truetype(name, 30)
        except OSError:
            continue
    return ImageFont.load_default(30)


def page(text: str) -> Image.Image:
    img = Image.new("RGB", (1240, 1754), "white")  # A4 at 150 dpi
    draw, f = ImageDraw.Draw(img), font()
    lines = [
        w for ln in text.splitlines() for w in textwrap.wrap(ln, 70) or [""]
    ]  # stay on the page
    for i, line in enumerate(lines):
        draw.text((90, 110 + i * 70), line, fill="black", font=f)
    return img


if __name__ == "__main__":
    for stem, ext in (("invoice", "png"), ("invoice_clear", "png"), ("deed", "pdf")):
        src = (FILES / f"{stem}.txt").read_text(encoding="utf-8")
        out = FILES / f"{stem}_scan.{ext}"
        page(src).save(out, **({"resolution": 150} if ext == "pdf" else {}))
        print(out.name, out.stat().st_size)
