"""Generate synthetic scans (PNG, image-only PDF) from synthetic documents, with a golden text.

Synthetic data only. Used to measure real OCR accuracy (docs/ocr-accuracy.md) and in tests.
Needs Pillow (in the `ocr` extra). Variants imitate common scan defects deterministically.
"""

import io
import random
from dataclasses import dataclass
from pathlib import Path

VARIANTS = ("clean", "lowres", "skew", "noisy")
_FONTS = ("arial.ttf", "DejaVuSans.ttf", "LiberationSans-Regular.ttf")


@dataclass(frozen=True)
class GoldenDoc:
    name: str
    lines: list[str]  # ground truth, one per rendered line


def json_lines(obj) -> list[str]:
    """Flatten a synthetic JSON document into `key: value` lines (strings, numbers only)."""
    out: list[str] = []

    def walk(n, prefix=""):
        if isinstance(n, dict):
            for k, v in n.items():
                if isinstance(v, dict | list):
                    walk(v, f"{prefix}{k}_")
                elif k != "synthetic":
                    out.append(f"{prefix}{k}: {v}")
        elif isinstance(n, list):
            for i, v in enumerate(n):
                walk(v, f"{prefix}{i}_")

    walk(obj)
    return out


def _font(size: int):
    from PIL import ImageFont

    for f in _FONTS:
        try:
            return ImageFont.truetype(f, size)
        except OSError:
            continue
    return ImageFont.load_default(size)


def render(lines: list[str], variant: str = "clean", seed: int = 7):
    """Return a PIL image of the lines, degraded per `variant`."""
    from PIL import Image, ImageDraw, ImageFilter

    rng = random.Random(seed)
    size = 18 if variant == "lowres" else 30
    font = _font(size)
    step = size + 14
    img = Image.new("L", (1400 if size > 20 else 800, step * (len(lines) + 2)), 255)
    d = ImageDraw.Draw(img)
    for i, line in enumerate(lines):
        d.text((40, step * (i + 1)), line, fill=20, font=font)
    if variant == "skew":
        img = img.rotate(1.8, expand=True, fillcolor=255, resample=Image.BICUBIC)
    if variant == "noisy":
        px = img.load()
        for _ in range(img.width * img.height // 60):
            x, y = rng.randrange(img.width), rng.randrange(img.height)
            px[x, y] = rng.choice((0, 255))
        img = img.filter(ImageFilter.GaussianBlur(0.6))
    return img.convert("RGB")


def to_png(img) -> bytes:
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return buf.getvalue()


def to_image_pdf(imgs) -> bytes:
    """Image-only PDF (no text layer), one page per image."""
    buf = io.BytesIO()
    imgs = list(imgs)
    imgs[0].save(buf, "PDF", save_all=True, append_images=imgs[1:], resolution=150)
    return buf.getvalue()


def write_golden_set(out: Path, docs: list[GoldenDoc]) -> list[tuple[Path, GoldenDoc, str]]:
    """Write every doc x variant as PNG and image-only PDF; return (path, doc, variant)."""
    out.mkdir(parents=True, exist_ok=True)
    made = []
    for doc in docs:
        for v in VARIANTS:
            img = render(doc.lines, v)
            for ext, data in (("png", to_png(img)), ("pdf", to_image_pdf([img]))):
                p = out / f"{doc.name}__{v}.{ext}"
                p.write_bytes(data)
                made.append((p, doc, v))
    return made


def make_synthetic_scans(out_dir: Path, packets_dir: Path | None = None) -> list[dict]:
    """Write synthetic scans (PNG + image-only PDF, 4 defect variants) of the synthetic packets.

    Returns [{"path", "doc", "variant", "truth": [lines]}] where `truth` is the golden text.
    """
    import json

    root = packets_dir or Path(__file__).resolve().parents[3] / "data" / "synthetic_packets"
    docs = [
        GoldenDoc(f"{f.parent.name}__{f.stem}", json_lines(json.loads(f.read_text("utf-8"))))
        for f in sorted(root.glob("packet_01_clean/*.json"))
    ]
    return [
        {"path": p, "doc": d.name, "variant": v, "truth": d.lines}
        for p, d, v in write_golden_set(Path(out_dir), docs)
    ]
