"""OCR engines behind one small interface, plus image preparation.

Two free, local engines: RapidOCR (ONNX, English/Chinese models, pip only) and the Tesseract CLI
(many languages incl. Hindi `hin` and Gujarati `guj`, needs the binary + traineddata installed).
Heavy packages are imported lazily so the API bundle never loads them (ADR-0005).
"""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

LANG_TESSERACT = {"en": "eng", "hi": "hin", "gu": "guj"}
DEFAULT_TESSERACT_PATHS = (r"C:\Program Files\Tesseract-OCR\tesseract.exe",)


def tessdata_dir() -> str | None:
    """Directory with *.traineddata: FINAI_TESSDATA_DIR wins, then TESSDATA_PREFIX, else the default."""
    for var in ("FINAI_TESSDATA_DIR", "TESSDATA_PREFIX"):
        v = os.environ.get(var, "").strip()
        if v and Path(v).is_dir():
            _ensure_tsv_config(Path(v))
            return v
    return None


def _ensure_tsv_config(td: Path) -> None:
    """Docling's Tesseract wrapper asks for the `tsv` config by name, which lives in
    `<tessdata>/configs`. A custom tessdata folder with only *.traineddata files lacks it, so copy
    the stock configs from the Tesseract install (idempotent, best effort)."""
    if (td / "configs" / "tsv").exists():
        return
    binary = shutil.which("tesseract") or next(
        (p for p in DEFAULT_TESSERACT_PATHS if Path(p).exists()), None
    )
    if not binary:
        return
    src = Path(binary).parent / "tessdata" / "configs"
    try:
        if src.is_dir():
            shutil.copytree(src, td / "configs", dirs_exist_ok=True)
    except OSError:
        pass


def find_tesseract() -> str | None:
    found = shutil.which("tesseract")
    if found:
        return found
    return next((p for p in DEFAULT_TESSERACT_PATHS if Path(p).exists()), None)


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


def group_lines(items: list[OcrLine], word_gap: float = 0.0) -> list[OcrLine]:
    """Join boxes that sit on the same visual row (table cells) into one line, left to right.

    Cells are separated by two spaces so table rows survive. Confidence is the minimum of the
    cells: a row is only as certain as its least certain cell.

    `word_gap` is for boxes that hold single words: neighbours closer than that many box heights
    are joined by one space, and a low mark such as "-" still belongs to the row it sits in.
    """
    reach = max if word_gap else min
    rows: list[list[OcrLine]] = []
    for it in sorted(items, key=lambda i: (i.bbox[1] + i.bbox[3]) / 2):
        mid, hgt = (it.bbox[1] + it.bbox[3]) / 2, max(it.bbox[3] - it.bbox[1], 1e-6)
        for row in rows:
            r = row[0]
            rm, rh = (r.bbox[1] + r.bbox[3]) / 2, max(r.bbox[3] - r.bbox[1], 1e-6)
            if abs(mid - rm) <= 0.5 * reach(hgt, rh):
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
        text = row[0].text
        for a, b in zip(row, row[1:], strict=False):
            near = b.bbox[0] - a.bbox[2] < word_gap * (box[3] - box[1])
            text += (" " if near else "  ") + b.text
        out.append(OcrLine(text, min(i.conf for i in row), box))
    return out


class RapidOcrEngine:
    name = "rapidocr"

    def __init__(self):
        self._engine = None

    def _load(self):
        if self._engine is None:
            try:
                from rapidocr_onnxruntime import RapidOCR

                self._engine = ("legacy", RapidOCR())
            except ImportError:
                try:  # the maintained package name (also what Docling uses)
                    from rapidocr import RapidOCR as RapidOCR2

                    self._engine = ("new", RapidOCR2())
                except ImportError as e:
                    raise OcrUnavailable("pip install rapidocr onnxruntime") from e
        return self._engine

    def languages(self) -> set[str]:
        return {"en"}

    def read_raw(self, img) -> list[OcrLine]:
        """Ungrouped detections (one box per text segment), normalised boxes."""
        import numpy as np

        w, h = img.size
        kind, eng = self._load()
        arr = np.array(img.convert("RGB"))
        triples = []
        if kind == "legacy":
            result, _ = eng(arr)
            triples = list(result or [])
        else:
            res = eng(arr)
            if res is not None and res.boxes is not None:
                triples = list(zip(res.boxes, res.txts, res.scores, strict=False))
        return [
            OcrLine(str(t).strip(), float(sc), _norm_box(box, w, h))
            for box, t, sc in triples
            if str(t).strip()
        ]

    def read(self, img, langs: list[str]) -> list[OcrLine]:
        return group_lines(self.read_raw(img))


class TesseractEngine:
    name = "tesseract"

    def __init__(self, binary: str | None = None):
        self.binary = binary or find_tesseract()
        self._langs: set[str] | None = None

    def _argv(self, *args: str, tail: tuple[str, ...] = ()) -> list[str]:
        """tessdata dir goes before the trailing config name (`tsv`), which must come last."""
        td = tessdata_dir()
        return [self.binary, *args, *(["--tessdata-dir", td] if td else []), *tail]

    def _installed(self) -> set[str]:
        if not self.binary:
            raise OcrUnavailable("tesseract binary not found")
        if self._langs is None:
            out = subprocess.run(  # noqa: S603 - fixed argv, no shell
                self._argv("--list-langs"),
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=20,
            ).stdout.split()
            self._langs = set(out[1:])
        return self._langs

    def languages(self) -> set[str]:
        inv = {v: k for k, v in LANG_TESSERACT.items()}
        return {inv[c] for c in self._installed() if c in inv}

    def _tsv(self, img, langs: list[str], psm: int | None) -> tuple[str, int, int]:
        have = self._installed()
        use = [LANG_TESSERACT[lg] for lg in langs if LANG_TESSERACT.get(lg) in have] or ["eng"]
        w, h = img.size
        extra = ["--psm", str(psm)] if psm else []
        with tempfile.TemporaryDirectory(prefix="kycbot-tess-", ignore_cleanup_errors=True) as d:
            p = Path(d) / "page.png"
            img.save(p)
            proc = subprocess.run(  # noqa: S603 - fixed argv, validated language codes
                self._argv(
                    str(p),
                    "stdout",
                    "-l",
                    "+".join(use),
                    *extra,
                    tail=("-c", "tessedit_create_tsv=1"),
                ),
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=120,
            )
        return proc.stdout, w, h

    def read(self, img, langs: list[str]) -> list[OcrLine]:
        """Automatic page segmentation first; sparse-text mode when it finds nothing (photos with
        shadows and borders defeat the automatic layout step)."""
        for psm in (None, 11):
            items = self._parse_tsv(*self._tsv(img, langs, psm))
            if items:
                break
        return group_lines(items)

    @staticmethod
    def _parse_tsv(tsv: str, w: int, h: int, merge: bool = True) -> list[OcrLine]:
        """Words in Tesseract's own order. With `merge`, words of one text line join into cells;
        a gap wider than 1.5 line heights starts a new cell (table columns stay separate)."""
        lines: dict[tuple, list[OcrLine]] = {}
        for row in tsv.splitlines()[1:]:
            c = row.split("\t")
            if len(c) < 12 or not c[11].strip() or float(c[10]) < 0:
                continue
            x, y, bw, bh = (int(c[6]), int(c[7]), int(c[8]), int(c[9]))
            wd = OcrLine(
                c[11].strip(), float(c[10]) / 100, _norm_box([(x, y), (x + bw, y + bh)], w, h)
            )
            lines.setdefault((c[1], c[2], c[3], c[4]), []).append(wd)
        out: list[OcrLine] = []
        for words in lines.values():
            if not merge:
                out += words
                continue
            cur = words[0]
            for wd in words[1:]:
                gap = wd.bbox[0] - cur.bbox[2]
                hh = max(cur.bbox[3] - cur.bbox[1], 1e-6) * (
                    h / w
                )  # box heights are normalised by h
                if gap * 1.0 < 1.5 * hh:
                    cur = OcrLine(
                        f"{cur.text} {wd.text}",
                        min(cur.conf, wd.conf),
                        (
                            cur.bbox[0],
                            min(cur.bbox[1], wd.bbox[1]),
                            wd.bbox[2],
                            max(cur.bbox[3], wd.bbox[3]),
                        ),
                    )
                else:
                    out.append(cur)
                    cur = wd
            out.append(cur)
        return out

    def read_words(self, img, langs: list[str]) -> list[OcrLine]:
        """Word-level boxes (no merging); used to place redaction boxes tightly."""
        for psm in (None, 11):
            items = self._parse_tsv(*self._tsv(img, langs, psm), merge=False)
            if items:
                break
        return items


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


def make_engine(preference: str = "auto", langs: list[str] | None = None) -> OcrEngine:
    """`auto`: Tesseract when a non-English language is wanted and installed, else RapidOCR."""
    langs = langs or ["en"]
    want_other = any(lg != "en" for lg in langs)
    tess = TesseractEngine()
    if preference == "tesseract" or (preference == "auto" and want_other and tess.binary):
        tess._installed()  # raises OcrUnavailable if the binary is missing
        return tess
    if preference in ("auto", "rapidocr"):
        try:
            import importlib.util

            if any(importlib.util.find_spec(m) for m in ("rapidocr", "rapidocr_onnxruntime")):
                return RapidOcrEngine()
            raise ImportError
        except ImportError:
            if preference == "auto" and tess.binary:
                return tess
    raise OcrUnavailable("No OCR engine installed (pip install rapidocr-onnxruntime).")


# --------------------------------------------------------------------------- image preparation
def estimate_skew(gray, max_angle: float = 8.0, step: float = 0.25) -> float:
    """Projection-profile search: the angle whose row sums are most peaked is the text baseline.
    Returns how far the page is turned, counter-clockwise; `straighten` turns it back."""
    import numpy as np
    from PIL import Image

    small = gray.copy()
    small.thumbnail((900, 900))
    arr = np.array(small, dtype=np.uint8)
    ink = arr < arr.mean() * 0.85
    if ink.sum() < 50:
        return 0.0
    bw = Image.fromarray((ink * 255).astype("uint8"))
    best, best_score = 0.0, -1.0
    a = -max_angle
    while a <= max_angle + 1e-9:
        # soft edges count as part ink: counting them as full ink favoured half a degree of turn
        rot = np.asarray(bw.rotate(a, resample=Image.BILINEAR, fillcolor=0), dtype="float32")
        score = float(np.var(rot.sum(axis=1)))
        if score > best_score:
            best, best_score = a, score
        a += step
    return -best if abs(best) >= 0.5 else 0.0


def straighten(img, skew: float):
    from PIL import Image

    return img.rotate(-skew, resample=Image.BICUBIC, expand=True, fillcolor=(255, 255, 255))


def flatten_background(gray):
    """Divide out uneven lighting (phone photos): a max-filtered, blurred copy estimates the paper."""
    import numpy as np
    from PIL import Image, ImageFilter

    w, h = gray.size
    small = gray.resize((max(w // 4, 1), max(h // 4, 1)), Image.BILINEAR)
    est = small.filter(ImageFilter.MaxFilter(15)).filter(ImageFilter.GaussianBlur(10))
    lo, hi = np.percentile(np.asarray(est), (5, 95))
    if hi - lo < 30:  # even lighting (scans, renders): dividing would only thicken the strokes
        return gray
    bg = est.resize((w, h), Image.BILINEAR)
    a = np.asarray(gray, dtype="float32") / np.maximum(np.asarray(bg, dtype="float32"), 1.0)
    return Image.fromarray((np.clip(a, 0, 1) * 255).astype("uint8"))


def trim_dark_edges(img, gray, limit: float = 0.08):
    """Crop shadow/table-edge strips that are much darker than the paper (phone photos)."""
    import numpy as np

    a = np.asarray(gray, dtype="float32")
    h, w = a.shape
    top, bot, left, right = 0, h, 0, w
    mh, mw = int(h * limit), int(w * limit)
    while top < mh and a[top : top + 3, left:right].mean() < 170:
        top += 1
    while h - bot < mh and a[bot - 3 : bot, left:right].mean() < 170:
        bot -= 1
    while left < mw and a[top:bot, left : left + 3].mean() < 170:
        left += 1
    while w - right < mw and a[top:bot, right - 3 : right].mean() < 170:
        right -= 1
    box = (left, top, right, bot)
    return (img, gray) if box == (0, 0, w, h) else (img.crop(box), gray.crop(box))


def prepare_image(img, *, max_side: int = 3000, min_side: int = 1400, min_tilt: float = 0.5):
    """Orient by EXIF, bound the resolution, boost contrast, straighten a page tilted by `min_tilt`
    degrees or more. Returns (image, degrees corrected)."""
    from PIL import ImageOps

    img = ImageOps.exif_transpose(img).convert("RGB")
    longest = max(img.size)
    if longest > max_side:  # bounded resolution: never process unbounded pixel counts
        scale = max_side / longest
        img = img.resize((int(img.width * scale), int(img.height * scale)))
    elif longest < min_side:
        scale = min(2.0, min_side / longest)
        img = img.resize((int(img.width * scale), int(img.height * scale)))
    gray = ImageOps.autocontrast(flatten_background(img.convert("L")), cutoff=1)
    img, gray = trim_dark_edges(img, gray)
    skew = estimate_skew(gray)
    if abs(skew) < min_tilt:
        skew = 0.0
    else:
        img = straighten(img, skew)
        gray = ImageOps.autocontrast(flatten_background(img.convert("L")), cutoff=1)
        img, gray = trim_dark_edges(img, gray)
    return ImageOps.colorize(gray, "black", "white").convert("RGB"), skew
