"""Secure document reader: verify the file, read each page the cheapest safe way, report honestly.

Pipeline per file: verify -> (per page) text layer, else prepare + OCR -> classify -> rows.
It never invents text. A page that cannot be read reliably is marked, and the document ends as
`needs_review` or `unreadable` so a person or a clearer upload resolves it.
"""

from __future__ import annotations

import hashlib
import io
import re
import threading
from dataclasses import dataclass
from pathlib import Path

from pydantic import BaseModel

from finai.agent1.constants import LEGIBILITY_MIN
from finai.agent1.reader import CANNOT_READ
from finai.ai.classify import RESTRICTED, RULES, classify
from finai.ai.fields import PageRead, QrCode, ReadStatus, TableRow
from finai.ai.ocr import OcrEngine, OcrUnavailable, prepare_image
from finai.uploads import TYPES

UNCLASSIFIED_REASON = "We could not tell what kind of document this is."


def only_type_unknown(reasons: list[str], values) -> bool:
    """Every page and value was read; only the kind of paper is unknown. A new copy would not help,
    so nobody may be told that it is hard to read: a person says what it is."""
    return reasons == [UNCLASSIFIED_REASON] and CANNOT_READ not in values


PDF_ACTIVE = (
    b"/JavaScript",
    b"/JS",
    b"/Launch",
    b"/EmbeddedFile",
    b"/OpenAction",
    b"/AA",
    b"/RichMedia",
)
# A key must end at a PDF name delimiter: subset-font names such as /AAAAAA+Arial or /JSxxxx are not
# active content (the plain substring test rejected ordinary browser-printed PDFs).
_ACTIVE_RE = re.compile(
    rb"/(?:" + rb"|".join(re.escape(t[1:]) for t in PDF_ACTIVE) + rb")(?![A-Za-z0-9_+.\-])"
)
AMOUNT = re.compile(
    r"(?<![\w.])(?:rs\.?|inr|\u20b9)?\s*\d{1,3}(?:,\d{2,3})*(?:\.\d{1,2})?(?![\w])", re.I
)
SCRIPTS = {"hi": (0x0900, 0x097F), "gu": (0x0A80, 0x0AFF)}


@dataclass(frozen=True)
class Limits:
    max_bytes: int = 10 * 1024 * 1024
    max_pages: int = 30
    max_pixels: int = 50_000_000  # decompression-bomb guard, checked before decoding
    render_dpi: int = 200
    min_text_chars: int = 40  # below this a PDF page counts as scanned
    ocr_orientation_floor: float = 0.85  # try other orientations below this mean confidence


class Line(BaseModel):
    page: int
    line: int
    text: str
    method: str  # text_layer | ocr | plain_text | json
    conf: float | None = None  # OCR confidence; None for exact text
    bbox: tuple[float, float, float, float] | None = None


class ReadOptions(BaseModel):
    """Per-call reading choices. `engine=None` means: select by language/quality/benchmark."""

    engine: str | None = None  # rapidocr | tesseract
    dpi: int = 200  # PDF rasterisation / Docling images_scale = dpi / 72
    langs: list[str] = ["en"]
    preprocess: bool = True  # EXIF, deskew, contrast for images and scans
    force_ocr: bool = False  # OCR every page even when a text layer exists


class Heading(BaseModel):
    page: int
    level: int = 1
    text: str
    bbox: tuple[float, float, float, float] | None = None


class TableCell(BaseModel):
    row: int
    col: int
    text: str
    header: bool = False
    bbox: tuple[float, float, float, float] | None = None


class Table(BaseModel):
    """A structured table (Docling TableFormer or a text-layer grid). `grid` is rows of cell text."""

    table_id: str
    page: int
    n_rows: int
    n_cols: int
    header_rows: int = 0
    grid: list[list[str]] = []
    cells: list[TableCell] = []
    bbox: tuple[float, float, float, float] | None = None


class Region(BaseModel):
    """A layout region Docling found (title, text, table, list, figure...), normalised bbox."""

    region_id: str
    page: int
    kind: str
    bbox: tuple[float, float, float, float] | None = None
    text_preview: str = ""


class KeyValue(BaseModel):
    page: int
    key: str
    value: str
    bbox: tuple[float, float, float, float] | None = None
    source: str = "docling"  # docling | label_pattern


class ReadDocument(BaseModel):
    document_id: str
    version: int
    sha256: str
    status: ReadStatus
    pages: list[PageRead] = []
    lines: list[Line] = []
    doc_type: str = "unknown"
    doc_type_confidence: float = 0.0
    restricted: bool = False
    table_rows: list[TableRow] = []
    warnings: list[str] = []
    reasons: list[str] = []  # sanitised, owner-safe wording
    # Optional, additive (Docling path). Older stored documents simply lack them.
    parser: str = "legacy"  # docling | legacy
    engine: str | None = None  # OCR engine actually used, None when no OCR ran
    parser_version: str | None = None
    headings: list[Heading] = []
    tables: list[Table] = []
    regions: list[Region] = []
    key_values: list[KeyValue] = []
    quality_score: float | None = None  # 0..1 overall reading quality
    reading_uncertainty: float | None = None  # 1 - mean OCR confidence (None for exact text)
    elapsed_seconds: float | None = None
    qr_codes: list[QrCode] = []  # outcome only, never the contents (finai.ai.qr)

    def text(self) -> str:
        return "\n".join(ln.text for ln in self.lines)


def _fail(base: dict, status: ReadStatus, reason: str) -> ReadDocument:
    return ReadDocument(**base, status=status, reasons=[reason])


def verify_file(name: str, data: bytes, limits: Limits) -> tuple[str, str | None]:
    """Returns (extension, None) when acceptable, else ("", reason). Never trusts the filename."""
    ext = Path(name).suffix.lower()
    if ext not in TYPES:
        return "", "unsupported file type"
    if not data or len(data) > limits.max_bytes:
        return "", "file is empty or over the size limit"
    if not TYPES[ext][1](data):
        return "", "file content does not match its type"
    return ext, None


_STREAM_RE = re.compile(rb"stream\r?\n.*?endstream", re.S)


def _pdf_active_content(data: bytes) -> bool:
    """Active-content keys in the PDF's object syntax. Compressed stream bodies are skipped: random
    bytes there contain "/AA" or "/JS" often enough to reject ordinary scans (measured), so objects
    hidden inside object streams are checked structurally through pypdf instead."""
    if _ACTIVE_RE.search(_STREAM_RE.sub(b"", data)) is not None:
        return True
    if b"/ObjStm" not in data:
        return False
    try:
        from pypdf import PdfReader

        r = PdfReader(io.BytesIO(data))
        if r.is_encrypted:
            return False
        root = r.trailer["/Root"]
        names = root.get("/Names") or {}
        if any(k in root for k in ("/OpenAction", "/AA")) or any(
            k in names for k in ("/JavaScript", "/EmbeddedFiles")
        ):
            return True
        for pg in r.pages:
            if "/AA" in pg:
                return True
            for a in pg.get("/Annots") or []:
                act = a.get_object().get("/A") or {}
                if act.get("/S") in ("/JavaScript", "/Launch"):
                    return True
    except Exception:  # noqa: BLE001 - unreadable structure: let the normal reader decide
        return False
    return False


def detect_scripts(text: str) -> list[str]:
    found = {"en"} if re.search(r"[A-Za-z]{3}", text) else set()
    for code, (lo, hi) in SCRIPTS.items():
        if any(lo <= ord(c) <= hi for c in text):
            found.add(code)
    return sorted(found)


_VOCAB = {
    w
    for kws, strong in RULES.values()
    for k in (*kws, *strong)
    for w in re.findall(r"[a-z]{3,}", k)
} | {
    # small words found on any English page, whatever the document is about
    *("the and for this that between shall from with you please agreement month year".split()),
    "name",
    "date",
    "address",
    "number",
    "registration",
    "amount",
    "total",
    "signature",
    "legal",
    "business",
}


def _orientation_score(lines, mean: float) -> float:
    """Upright text contains real words; sideways or upside-down OCR is high-confidence noise."""
    words = [w for ln in lines for w in re.findall(r"[a-z]{3,}", ln.text.lower())]
    hits = sum(w in _VOCAB for w in words)
    # noise makes many lines of low confidence, so the number of lines alone proves nothing
    return hits * 10 + sum(ln.conf or 0.0 for ln in lines) * mean


def _ocr_page(engine: OcrEngine, img, langs: list[str], limits: Limits):
    """OCR with an orientation search only when the first pass looks wrong."""
    # RapidOCR follows a slightly tilted line by itself; turning the page first blurs it a little and
    # costs the spaces between words
    prepared, skew = prepare_image(img, min_tilt=3.0 if engine.name == "rapidocr" else 0.5)
    best = (-1.0, [], 0)  # (score, lines, rotation)
    for rot in (0, 90, 180, 270):
        im = prepared if rot == 0 else prepared.rotate(rot, expand=True, fillcolor=(255, 255, 255))
        lines = engine.read(im, langs)
        mean = sum(ln.conf for ln in lines) / len(lines) if lines else 0.0
        score = _orientation_score(lines, mean)
        if score > best[0]:
            best = (score, lines, rot)
        if rot == 0 and len(lines) >= 3 and mean >= limits.ocr_orientation_floor:
            break
    return best[1], best[2], skew


def native_dpi(page, floor: int = 150, ceil: int = 300) -> int | None:
    """Resolution of the page's embedded scan, from its pixel width vs page width in points.
    Rendering at that resolution avoids resampling the scan (up-sampling blurs small Indic glyphs)."""
    try:
        imgs = list(page.images)
        if not imgs:
            return None
        px = max(i.image.size[0] for i in imgs)
        return int(max(floor, min(ceil, round(px / float(page.mediabox.width) * 72))))
    except Exception:  # noqa: BLE001
        return None


# An A4 page at 300 dpi. Some scanners write one point per pixel, which makes the page look four times
# too large; drawing that at 150 dpi took 37 million pixels a page and exhausted the reader's memory.
PAGE_PIXELS = 9_000_000


# PDFium, which draws PDF pages, crashes the whole program when two threads use it at the same time.
# Every call goes through this lock, and everything it made is closed before the lock is given back.
_PDFIUM = threading.Lock()


def _open_pdf(data: bytes):
    try:
        import pypdfium2 as pdfium
    except ImportError as e:
        raise OcrUnavailable("pip install pypdfium2 to OCR scanned PDFs") from e
    return pdfium.PdfDocument(data)


def pdf_page_count(data: bytes) -> int:
    with _PDFIUM:
        pdf = _open_pdf(data)
        try:
            return len(pdf)
        finally:
            pdf.close()


def _render_pdf_page(data: bytes, idx: int, dpi: int, max_pixels: int = PAGE_PIXELS):
    with _PDFIUM:
        pdf = _open_pdf(data)
        try:
            page = pdf[idx]
            w, h = page.get_size()
            scale = min(
                dpi / 72, (max_pixels / max(w * h, 1)) ** 0.5
            )  # a huge MediaBox cannot blow memory
            bitmap = page.render(scale=scale)
            img = bitmap.to_pil().copy()  # its own memory: the bitmap's is freed next
            bitmap.close()
            page.close()
            return img
        finally:
            pdf.close()


def read_document(
    name: str,
    data: bytes,
    *,
    document_id: str,
    version: int = 1,
    engine: OcrEngine | None = None,
    limits: Limits = Limits(),  # noqa: B008 - frozen dataclass
    langs: list[str] | None = None,
    options: ReadOptions | None = None,
    parser: str | None = None,
) -> ReadDocument:
    """`parser`: docling | legacy | auto (default: env FINAI_PARSER, else auto = Docling if importable).

    Docling is the primary parser (ADR-0022); the legacy reader (text layer + RapidOCR/Tesseract
    directly) is the fallback when Docling is not installed, or when `engine` is injected (tests).
    """
    langs = langs or (options.langs if options else None) or ["en"]
    base = dict(document_id=document_id, version=version, sha256=hashlib.sha256(data).hexdigest())
    ext, why = verify_file(name, data, limits)
    if why:
        status = (
            ReadStatus.UNSUPPORTED if "type" in why and "match" not in why else ReadStatus.REJECTED
        )
        return _fail(
            base,
            status,
            "This file could not be accepted. Please upload a PDF, image or text file.",
        )
    doc = ReadDocument(**base, status=ReadStatus.OK)
    # An injected engine with no explicit parser means "use exactly this engine" (tests, legacy).
    mode = parser or ("legacy" if engine is not None else None)
    if ext in (".pdf", ".png", ".jpg", ".jpeg"):
        from finai.ai import docling_reader as dr

        if dr.wanted(mode):
            opts = (options or ReadOptions()).model_copy(update={"langs": langs})
            done = dr.read_with_docling(name, data, ext, base, limits, opts)
            if done is not None:
                return done
    try:
        if ext in (".txt", ".json"):
            _read_plain(doc, ext, data)
        elif ext == ".pdf":
            early = _read_pdf(doc, data, engine, limits, langs)
            if early:
                return early
        else:
            early = _read_image(doc, data, engine, limits, langs)
            if early:
                return early
    except OcrUnavailable:
        return _fail(
            base, ReadStatus.OCR_UNAVAILABLE, "Reading scanned files is not available right now."
        )
    except Exception:  # noqa: BLE001 - a hostile or broken file must never crash the worker
        return _fail(
            base, ReadStatus.CORRUPT, "This file appears damaged. Please upload a fresh copy."
        )
    return _finish(doc)


def _read_plain(doc: ReadDocument, ext: str, data: bytes) -> None:
    text = data.decode("utf-8", "replace")
    if ext == ".json":
        import json

        obj = json.loads(text)
        rows: list[str] = []

        def walk(n, path=""):
            if isinstance(n, dict):
                for k, v in n.items():
                    walk(v, f"{path}{k}_") if isinstance(v, dict | list) else rows.append(
                        f"{path}{k}: {v}"
                    )
            elif isinstance(n, list):
                for i, v in enumerate(n):
                    walk(v, f"{path}{i}_")

        walk(obj)
        text = "\n".join(rows)
    method = "json" if ext == ".json" else "plain_text"
    doc.pages = [PageRead(page=1, method=method, line_count=0)]
    for n, ln in enumerate([x for x in text.splitlines() if x.strip()], 1):
        doc.lines.append(Line(page=1, line=n, text=ln.strip(), method=method))
    doc.pages[0].line_count = len(doc.lines)


_INVISIBLE = re.compile(rb"(?<![\d.])[37]\s+Tr\b")  # PDF text modes 3 and 7: drawn, never shown
HIDDEN_TEXT = "This PDF holds text that nobody can see. Only what the page shows was read."


def has_invisible_text(page) -> bool:
    """Text a person cannot see must not be believed over what they can see, whether it comes from
    an earlier OCR program or from someone who wants the checks to read another total."""
    try:
        streams = [page.get_contents()]
        forms = (page.get("/Resources") or {}).get("/XObject") or {}
        streams += [f.get_object() for f in forms.values()]
        return any(
            _INVISIBLE.search(s.get_data())
            for s in streams
            if s is not None and s.get("/Subtype") != "/Image"
        )
    except Exception:  # noqa: BLE001 - cannot tell: treat the page as a picture
        return True


def _read_pdf(doc, data, engine, limits, langs) -> ReadDocument | None:
    from pypdf import PdfReader

    base = {k: getattr(doc, k) for k in ("document_id", "version", "sha256")}
    if _pdf_active_content(data):
        return _fail(
            base, ReadStatus.REJECTED, "This PDF contains active content and was not opened."
        )
    reader = PdfReader(io.BytesIO(data))
    if reader.is_encrypted and not reader.decrypt(""):
        return _fail(
            base,
            ReadStatus.PASSWORD_PROTECTED,
            "This PDF is password protected. Please upload an unlocked copy.",
        )
    n = len(reader.pages)
    if n == 0 or n > limits.max_pages:
        return _fail(base, ReadStatus.REJECTED, f"PDFs may have 1 to {limits.max_pages} pages.")
    lineno = 0
    for i, page in enumerate(reader.pages):
        text = (page.extract_text() or "").strip()
        hidden = bool(text) and has_invisible_text(page)
        if hidden and HIDDEN_TEXT not in doc.warnings:
            doc.warnings.append(HIDDEN_TEXT)
        if len(text) >= limits.min_text_chars and not hidden:  # digital page: exact text, no OCR
            texts = [t.strip() for t in text.splitlines() if t.strip()]
            doc.pages.append(
                PageRead(
                    page=i + 1,
                    method="text_layer",
                    line_count=len(texts),
                    languages=detect_scripts(text),
                )
            )
            for j, t in enumerate(texts, 1):
                doc.lines.append(Line(page=i + 1, line=j, text=t, method="text_layer"))
            continue
        if engine is None:
            raise OcrUnavailable("scanned page and no OCR engine")
        img = _render_pdf_page(data, i, native_dpi(page) or limits.render_dpi)
        _add_ocr_page(doc, img, i + 1, engine, limits, langs)
        lineno += 1
    return None


def _read_image(doc, data, engine, limits, langs) -> ReadDocument | None:
    from PIL import Image

    base = {k: getattr(doc, k) for k in ("document_id", "version", "sha256")}
    old = Image.MAX_IMAGE_PIXELS
    Image.MAX_IMAGE_PIXELS = limits.max_pixels  # restored below: never leak a global change
    try:
        return _read_image_checked(doc, data, engine, limits, langs, base)
    except Image.DecompressionBombError:
        return _fail(base, ReadStatus.REJECTED, "This image is too large.")
    finally:
        Image.MAX_IMAGE_PIXELS = old


def _read_image_checked(doc, data, engine, limits, langs, base) -> ReadDocument | None:
    from PIL import Image

    probe = Image.open(io.BytesIO(data))
    w, h = probe.size
    if w * h > limits.max_pixels or getattr(probe, "n_frames", 1) > 1:
        return _fail(base, ReadStatus.REJECTED, "This image is too large or has several frames.")
    probe.verify()  # structural check; the image must be reopened afterwards
    img = Image.open(io.BytesIO(data))
    img.load()
    if engine is None:
        raise OcrUnavailable("image and no OCR engine")
    _add_ocr_page(doc, img, 1, engine, limits, langs)
    return None


def _add_ocr_page(
    doc: ReadDocument, img, page_no: int, engine: OcrEngine, limits: Limits, langs: list[str]
) -> None:
    lines, rot, skew = _ocr_page(engine, img, langs, limits)
    mean = sum(ln.conf for ln in lines) / len(lines) if lines else None
    quality = (
        "unreadable"
        if not lines
        else ("low" if mean is not None and mean < LEGIBILITY_MIN else "ok")
    )
    doc.pages.append(
        PageRead(
            page=page_no,
            method="ocr" if lines else "none",
            line_count=len(lines),
            mean_confidence=None if mean is None else round(mean, 3),
            rotation_degrees=rot,
            deskew_degrees=round(skew, 1),
            quality=quality,
            languages=sorted(set(langs) & engine.languages()),
        )
    )
    for j, ln in enumerate(lines, 1):
        doc.lines.append(
            Line(
                page=page_no,
                line=j,
                text=ln.text,
                method="ocr",
                conf=round(ln.conf, 3),
                bbox=ln.bbox,
            )
        )


def table_rows(doc: ReadDocument) -> list[TableRow]:
    """Rows with 2+ cells and at least one amount: financial lines kept cell by cell."""
    rows = []
    for ln in doc.lines:
        cells = [c.strip() for c in re.split(r"\s{2,}|\t|\s\|\s", ln.text) if c.strip()]
        amounts = [c for c in cells if AMOUNT.fullmatch(c.strip()) and re.search(r"\d", c)]
        if len(cells) >= 2 and amounts:
            rows.append(TableRow(page=ln.page, line=ln.line, cells=cells, amounts=amounts))
    return rows


def _finish(doc: ReadDocument) -> ReadDocument:
    text = doc.text()
    kind, conf, _ = classify(text)
    doc.doc_type, doc.doc_type_confidence = kind, conf
    doc.restricted = kind in RESTRICTED
    doc.table_rows = table_rows(doc)
    bad = [p for p in doc.pages if p.quality != "ok" or p.method == "none"]
    if not doc.lines:
        doc.status, doc.reasons = (
            ReadStatus.UNREADABLE,
            ["No readable text found. Please upload a clearer copy."],
        )
    elif bad:
        doc.status = ReadStatus.NEEDS_REVIEW
        doc.reasons = [f"Page {p.page} is hard to read. A clearer copy may help." for p in bad]
    elif kind == "unknown":
        doc.status = ReadStatus.NEEDS_REVIEW
        doc.reasons = [UNCLASSIFIED_REASON]
    return doc
