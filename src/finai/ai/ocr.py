"""OCR engines behind one small interface, plus image preparation.

Two free, local engines: RapidOCR (ONNX, English/Chinese models, pip only) and the Tesseract CLI
(many languages incl. Hindi `hin` and Gujarati `guj`, needs the binary + traineddata installed).
Heavy packages are imported lazily so the API bundle never loads them (ADR-0005).
"""

from __future__ import annotations

import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

LANG_TESSERACT = {"en": "eng", "hi": "hin", "gu": "guj"}


class OcrUnavailable(RuntimeError):
    """No usable OCR engine (package or binary missing)."""


@dataclass(frozen=True)
class OcrLine:
    text: str
    conf: float  # 0..1
    bbox: tuple[float, float, float, float]  # normalised 0..1: x0, y0, x1, y1


class OcrEngine(Protocol):
    name: str

    def languages(self) -> set[str]: ...
    def read(self, img, langs: list[str]) -> list[OcrLine]: ...


def _norm_box(pts, w: int, h: int) -> tuple[float, float, float, float]:
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    clamp = lambda v: max(0.0, min(1.0, v))  # noqa: E731
    return (clamp(min(xs) / w), clamp(min(ys) / h), clamp(max(xs) / w), clamp(max(ys) / h))


def group_lines(items: list[OcrLine]) -> list[OcrLine]:
    """Join boxes that sit on the same visual row (table cells) into one line, left to right.

    Cells are separated by two spaces so table rows survive. Confidence is the minimum of the
    cells: a row is only as certain as its least certain cell.
    """
    rows: list[list[OcrLine]] = []
    for it in sorted(items, key=lambda i: (i.bbox[1] + i.bbox[3]) / 2):
        mid, hgt = (it.bbox[1] + it.bbox[3]) / 2, max(it.bbox[3] - it.bbox[1], 1e-6)
        for row in rows:
            r = row[0]
            rm, rh = (r.bbox[1] + r.bbox[3]) / 2, max(r.bbox[3] - r.bbox[1], 1e-6)
            if abs(mid - rm) <= 0.5 * min(hgt, rh):
                row.append(it)
                break
        else:
            rows.append([it])
    out = []
    for row in rows:
        row.sort(key=lambda i: i.bbox[0])
        box = (
            min(i.bbox[0] for i in row),
            min(i.bbox[1] for i in row),
            max(i.bbox[2] for i in row),
            max(i.bbox[3] for i in row),
        )
        out.append(OcrLine("  ".join(i.text for i in row), min(i.conf for i in row), box))
    return out


class RapidOcrEngine:
    name = "rapidocr"

    def __init__(self):
        self._engine = None

    def _load(self):
        if self._engine is None:
            try:
                from rapidocr_onnxruntime import RapidOCR  # classic package
            except ImportError:
                try:
                    from rapidocr import RapidOCR  # current package (3.x), same models bundled
                except ImportError as e:
                    raise OcrUnavailable("pip install rapidocr-onnxruntime (or rapidocr)") from e
            self._engine = RapidOCR()
        return self._engine

    @staticmethod
    def _triples(raw):
        """Both packages as (box, text, score): classic returns ([[box, text, score], ...], elapsed);
        the 3.x package returns an object with parallel `boxes`, `txts` and `scores`."""
        if hasattr(raw, "txts"):
            boxes = raw.boxes if raw.boxes is not None else []
            return list(zip(boxes, raw.txts or (), raw.scores or (), strict=False))
        result = raw[0] if isinstance(raw, tuple) else raw
        return result or []

    def languages(self) -> set[str]:
        return {"en"}

    def read(self, img, langs: list[str]) -> list[OcrLine]:
        import numpy as np

        w, h = img.size
        raw = self._load()(np.array(img.convert("RGB")))
        items = []
        for box, text, score in self._triples(raw):
            if str(text).strip():
                items.append(OcrLine(str(text).strip(), float(score), _norm_box(box, w, h)))
        return group_lines(items)


class TesseractEngine:
    name = "tesseract"

    def __init__(self, binary: str | None = None):
        self.binary = binary or shutil.which("tesseract")
        self._langs: set[str] | None = None

    def _installed(self) -> set[str]:
        if not self.binary:
            raise OcrUnavailable("tesseract binary not found")
        if self._langs is None:
            out = subprocess.run(  # noqa: S603 - fixed argv, no shell
                [self.binary, "--list-langs"], capture_output=True, text=True, timeout=20
            ).stdout.split()
            self._langs = set(out[1:])
        return self._langs

    def languages(self) -> set[str]:
        inv = {v: k for k, v in LANG_TESSERACT.items()}
        return {inv[c] for c in self._installed() if c in inv}

    def read(self, img, langs: list[str]) -> list[OcrLine]:
        have = self._installed()
        use = [LANG_TESSERACT[lg] for lg in langs if LANG_TESSERACT.get(lg) in have] or ["eng"]
        w, h = img.size
        with tempfile.TemporaryDirectory(prefix="kycbot-tess-") as d:  # always removed
            p = Path(d) / "page.png"
            img.save(p)
            proc = subprocess.run(  # noqa: S603 - fixed argv, validated language codes
                [self.binary, str(p), "stdout", "-l", "+".join(use), "tsv"],
                capture_output=True,
                text=True,
                timeout=120,
            )
        items = []
        for row in proc.stdout.splitlines()[1:]:
            c = row.split("\t")
            if len(c) < 12 or not c[11].strip() or float(c[10]) < 0:
                continue
            x, y, bw, bh = (int(c[6]), int(c[7]), int(c[8]), int(c[9]))
            items.append(
                OcrLine(
                    c[11].strip(), float(c[10]) / 100, _norm_box([(x, y), (x + bw, y + bh)], w, h)
                )
            )
        return group_lines(_merge_words(items))


def _merge_words(words: list[OcrLine]) -> list[OcrLine]:
    """Tesseract emits words; keep wide gaps as cell breaks by merging only near neighbours."""
    out: list[OcrLine] = []
    for wd in sorted(words, key=lambda i: ((i.bbox[1] + i.bbox[3]) / 2, i.bbox[0])):
        if out:
            p = out[-1]
            same_row = abs((wd.bbox[1] + wd.bbox[3]) / 2 - (p.bbox[1] + p.bbox[3]) / 2) < 0.5 * (
                p.bbox[3] - p.bbox[1]
            )
            if same_row and wd.bbox[0] - p.bbox[2] < 1.5 * (p.bbox[3] - p.bbox[1]):
                out[-1] = OcrLine(
                    f"{p.text} {wd.text}",
                    min(p.conf, wd.conf),
                    (p.bbox[0], min(p.bbox[1], wd.bbox[1]), wd.bbox[2], max(p.bbox[3], wd.bbox[3])),
                )
                continue
        out.append(wd)
    return out


def rapidocr_installed() -> bool:
    """True when either RapidOCR package can be imported."""
    for mod in ("rapidocr_onnxruntime", "rapidocr"):
        try:
            __import__(mod)
            return True
        except ImportError:
            continue
    return False


def make_engine(preference: str = "auto", langs: list[str] | None = None) -> OcrEngine:
    """`auto`: Tesseract when a non-English language is wanted and installed, else RapidOCR."""
    langs = langs or ["en"]
    want_other = any(lg != "en" for lg in langs)
    tess = TesseractEngine()
    if preference == "tesseract" or (preference == "auto" and want_other and tess.binary):
        tess._installed()  # raises OcrUnavailable if the binary is missing
        return tess
    if preference in ("auto", "rapidocr"):
        if rapidocr_installed():
            return RapidOcrEngine()
        if preference == "auto" and tess.binary:
            return tess
    raise OcrUnavailable("No OCR engine installed (pip install rapidocr-onnxruntime).")


# --------------------------------------------------------------------------- image preparation
def estimate_skew(gray, max_angle: float = 8.0, step: float = 0.5) -> float:
    """Projection-profile search: the angle whose row sums are most peaked is the text baseline."""
    import numpy as np
    from PIL import Image

    small = gray.copy()
    small.thumbnail((700, 700))
    arr = np.array(small, dtype=np.uint8)
    ink = arr < arr.mean() * 0.85
    if ink.sum() < 50:
        return 0.0
    bw = Image.fromarray((ink * 255).astype("uint8"))
    best, best_score = 0.0, -1.0
    a = -max_angle
    while a <= max_angle + 1e-9:
        rot = np.array(bw.rotate(a, resample=Image.BILINEAR, fillcolor=0)) > 0
        score = float(np.var(rot.sum(axis=1)))
        if score > best_score:
            best, best_score = a, score
        a += step
    return -best if abs(best) >= step else 0.0


def prepare_image(img, *, max_side: int = 3000, min_side: int = 1400):
    """Orient by EXIF, bound the resolution, boost contrast, straighten. Returns (image, skew)."""
    from PIL import ImageOps

    img = ImageOps.exif_transpose(img).convert("RGB")
    longest = max(img.size)
    if longest > max_side:  # bounded resolution: never process unbounded pixel counts
        scale = max_side / longest
        img = img.resize((int(img.width * scale), int(img.height * scale)))
    elif longest < min_side:
        scale = min(2.0, min_side / longest)
        img = img.resize((int(img.width * scale), int(img.height * scale)))
    gray = ImageOps.autocontrast(img.convert("L"), cutoff=1)
    skew = estimate_skew(gray)
    if abs(skew) >= 0.5:
        img = img.rotate(skew, expand=True, fillcolor=(255, 255, 255))
        gray = ImageOps.autocontrast(img.convert("L"), cutoff=1)
    return ImageOps.colorize(gray, "black", "white").convert("RGB"), skew
