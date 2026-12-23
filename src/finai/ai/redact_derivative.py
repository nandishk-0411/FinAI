"""Irreversibly redacted derivatives of uploaded documents, for the officer portal.

DEFAULT DENY. The derivative is a blank page on to which only approved words are copied: form
wording and labelled invoice figures (`finai.redaction`). Other recognised words become black boxes.
Anything OCR does not recognise at all (photograph, signature, QR code, handwriting) is never
copied, so it cannot leak. The output is image-only: no text layer, fonts, annotations or metadata.

The result is read again with OCR. If any identifier, any value extracted from the document, or any
word the rules do not allow can still be read, the page is withheld and the report says
`status="needs_manual_redaction"`. Reports hold counts and page numbers, never values.
"""

from __future__ import annotations

import io
import re
from dataclasses import dataclass, field

from finai.ai.ocr import (
    OcrLine,
    OcrUnavailable,
    RapidOcrEngine,
    TesseractEngine,
    estimate_skew,
    find_tesseract,
    straighten,
)
from finai.pii import sensitive_spans
from finai.redaction import officer_words

MAX_PIXELS = 40_000_000  # an uploaded picture larger than this is refused
PAGE_PIXELS = 9_000_000  # a PDF page is drawn no larger than A4 at 300 dpi
DPI = 200
PAD = 3  # pixels added around each box
COVER_ROUNDS = 2
MIN_CONF = 0.6  # a word read with less confidence than this is never copied


class RedactionError(RuntimeError):
    """Could not produce a safe derivative; the caller must show nothing."""


@dataclass
class Report:
    status: str = "ok"  # ok | needs_manual_redaction
    pages: int = 0
    boxes: dict[str, int] = field(default_factory=dict)  # category -> count
    engines: list[str] = field(default_factory=list)
    residual_pages: list[int] = field(default_factory=list)
    metadata_stripped: bool = True
    text_layer_present: bool = False

    def dump(self) -> dict:
        return {
            "status": self.status,
            "pages": self.pages,
            "boxes": dict(self.boxes),
            "engines": list(self.engines),
            "residual_pages": list(self.residual_pages),
            "metadata_stripped": self.metadata_stripped,
            "text_layer_present": self.text_layer_present,
        }


def _px(b, w: int, h: int) -> tuple[int, int, int, int]:
    return (int(b[0] * w), int(b[1] * h), int(b[2] * w + 0.999), int(b[3] * h + 0.999))


def _line_groups(words: list[OcrLine]) -> list[list[OcrLine]]:
    rows: list[list[OcrLine]] = []
    for wd in sorted(words, key=lambda i: ((i.bbox[1] + i.bbox[3]) / 2, i.bbox[0])):
        mid, hh = (wd.bbox[1] + wd.bbox[3]) / 2, max(wd.bbox[3] - wd.bbox[1], 1e-6)
        for row in rows:
            r = row[-1]
            if abs(mid - (r.bbox[1] + r.bbox[3]) / 2) <= 0.6 * hh:
                row.append(wd)
                break
        else:
            rows.append([wd])
    for row in rows:
        row.sort(key=lambda i: i.bbox[0])
    return rows


def _ocr_items(img, engines: list) -> list[tuple[str, list[OcrLine]]]:
    out = []
    for e in engines:
        try:
            if isinstance(e, TesseractEngine):
                out.append((e.name, e.read_words(img, ["en"])))
            else:
                out.append((e.name, e.read_raw(img)))
        except OcrUnavailable:
            continue
    if not out:  # nothing looked at the page
        raise RedactionError("No OCR engine could read the page.")
    return out


def _engines() -> list:
    eng: list = []
    if find_tesseract():
        eng.append(TesseractEngine())  # first: word boxes
    try:
        r = RapidOcrEngine()
        r._load()
        eng.append(r)
    except OcrUnavailable:
        pass
    if not eng:
        raise RedactionError("No OCR engine available to locate text.")
    return eng


def _classify(items: list[OcrLine]) -> list[tuple[OcrLine, bool]]:
    """Each OCR item with whether it may be copied. A line segment is copied only if every word
    in it may be."""
    out = []
    for row in _line_groups(items):
        words, spans = [], []
        for it in row:
            parts = it.text.split()
            spans.append((it, len(words), len(words) + len(parts)))
            words += parts
        ok = officer_words(words)
        out += [(it, a < b and all(ok[a:b])) for it, a, b in spans]
    return out


def _plausible(item: OcrLine, size: tuple[int, int], typical: float) -> bool:
    """A box far larger than its text is a picture misread as a word: never copy it."""
    x0, y0, x1, y1 = _px(item.bbox, *size)
    h, w = y1 - y0, x1 - x0
    return item.conf >= MIN_CONF and h <= 2 * typical and w <= h * (len(item.text) + 2)


def _compose(img, items: list[OcrLine]):
    """A blank page carrying only the approved words. Returns (page, proof, shown, hidden).

    `proof` is the same page with white where `page` has solid black. It keeps every copied pixel,
    and is what gets read again: OCR misreads the black boxes themselves as words."""
    from PIL import Image, ImageDraw

    page = Image.new("RGB", img.size, "white")
    heights = sorted((b.bbox[3] - b.bbox[1]) * img.size[1] for b in items)
    typical = heights[len(heights) // 2] if heights else 0.0
    hidden, shown = [], 0
    for item, ok in _classify(items):
        x0, y0, x1, y1 = _px(item.bbox, *img.size)
        box = (max(x0 - PAD, 0), max(y0 - PAD, 0), x1 + PAD, y1 + PAD)
        if ok and _plausible(item, img.size, typical):
            page.paste(img.crop(box), box[:2])
            shown += 1
        else:
            hidden.append(box)
    d = ImageDraw.Draw(page)
    for x0, y0, x1, y1 in hidden:  # painted last, so no copied crop can show under a box
        d.rectangle((x0, y0, min(x1, img.size[0]), y1), fill=(0, 0, 0))
    proof = page.copy()
    d = ImageDraw.Draw(proof)
    for x0, y0, x1, y1 in hidden:
        d.rectangle((x0, y0, min(x1, img.size[0]), y1), fill=(255, 255, 255))
    return page, proof, shown, len(hidden)


def _leaks(page, engines, forbidden: list[str]) -> list[OcrLine] | None:
    """Read the finished page again: what is readable and should not be. None means that a known private
    value is readable somewhere, so no part of the page can be trusted."""
    out: list[OcrLine] = []
    for _, items in _ocr_items(page, engines):
        text = "\n".join(" ".join(w.text for w in row) for row in _line_groups(items))
        compact = _compact(text)
        if any(f in compact for f in forbidden) or sensitive_spans(text):
            return None
        for row in _line_groups(items):
            pairs = [(it, w) for it in row if it.conf >= MIN_CONF for w in it.text.split()]
            flags = officer_words([w for _, w in pairs])
            # fragments of one or two characters are noise from box edges, not identifying words
            out += [
                it
                for (it, w), ok in zip(pairs, flags, strict=True)
                if not ok and len(re.sub(r"\W", "", w)) >= 3
            ]
    return out


def _cover(img, items: list[OcrLine], fill):
    from PIL import ImageDraw

    d = ImageDraw.Draw(img)
    for it in items:
        x0, y0, x1, y1 = _px(it.bbox, *img.size)
        d.rectangle((x0 - PAD, y0 - PAD, x1 + PAD, y1 + PAD), fill=fill)


def _notice(size: tuple[int, int], text: str):
    from PIL import Image, ImageDraw

    im = Image.new("RGB", size, (60, 60, 60))
    ImageDraw.Draw(im).text((24, 24), text, fill=(235, 235, 235))
    return im


def _render_pages(name: str, data: bytes):
    from PIL import Image, ImageOps

    ext = name.lower().rsplit(".", 1)[-1]
    if ext == "pdf":
        import pypdfium2 as pdfium

        pdf = pdfium.PdfDocument(data)
        try:
            for i in range(len(pdf)):
                w, h = pdf[i].get_size()
                scale = min(DPI / 72, (PAGE_PIXELS / max(w * h, 1)) ** 0.5)
                yield i, pdf[i].render(scale=scale).to_pil().convert("RGB")
        finally:
            pdf.close()
    elif ext in ("png", "jpg", "jpeg"):
        old = Image.MAX_IMAGE_PIXELS
        Image.MAX_IMAGE_PIXELS = MAX_PIXELS
        try:
            im = ImageOps.exif_transpose(Image.open(io.BytesIO(data))).convert("RGB")
        finally:
            Image.MAX_IMAGE_PIXELS = old
        yield 0, im
    else:
        raise RedactionError("Unsupported file type for a redacted derivative.")


def make_redacted_derivative(
    name: str, data: bytes, *, forbidden: tuple[str, ...] = ()
) -> tuple[bytes, str, dict]:
    """Returns (bytes, media_type, report). PDF in -> image-only PDF out; image in -> PNG out.

    `forbidden` are values already extracted from this document by another reader. None of them may
    be readable in the result."""
    engines = _engines()
    values = [c for c in (_compact(v) for v in forbidden) if len(c) >= 4]
    rep = Report(engines=[e.name for e in engines])
    is_pdf = name.lower().endswith(".pdf")
    pages = []
    for idx, img in _render_pages(name, data):
        skew = estimate_skew(img.convert("L"))
        if abs(skew) >= 0.5:  # boxes are level: on a tilted line they cut into the next word
            img = straighten(img, skew)
        items = _ocr_items(img, engines[:1])[0][1]
        page, proof, shown, hidden = _compose(img, items)
        rep.boxes["hidden"] = rep.boxes.get("hidden", 0) + hidden
        rep.boxes["shown"] = rep.boxes.get("shown", 0) + shown
        leaks = _leaks(proof, engines, values) if items else None
        for _ in range(
            COVER_ROUNDS
        ):  # one misread word must not hide a whole page: cover it, look again
            if not leaks:
                break
            _cover(page, leaks, (0, 0, 0))
            _cover(proof, leaks, (255, 255, 255))
            leaks = _leaks(proof, engines, values)
        if leaks is None or leaks:
            rep.residual_pages.append(idx + 1)
            page = _notice(img.size, "Masked preview withheld. This page needs manual review.")
        pages.append(page)
    rep.pages = len(pages)
    if rep.residual_pages:
        rep.status = "needs_manual_redaction"
    if is_pdf:
        return _image_pdf(pages), "application/pdf", rep.dump()
    buf = io.BytesIO()
    pages[0].save(buf, "PNG")  # no pnginfo: no text chunks, no EXIF
    return buf.getvalue(), "image/png", rep.dump()


def _image_pdf(pages) -> bytes:
    """Image-only PDF with a fresh, minimal info dict (no title, author, dates, XMP)."""
    from pypdf import PdfReader, PdfWriter

    buf = io.BytesIO()
    pages[0].save(buf, "PDF", save_all=True, append_images=pages[1:], resolution=DPI, quality=85)
    reader = PdfReader(io.BytesIO(buf.getvalue()))
    writer = PdfWriter()
    for p in reader.pages:
        writer.add_page(p)
    writer.add_metadata({"/Producer": "KYCBOT redacted derivative"})
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


# ------------------------------------------------------------------ verification
def _compact(s: str) -> str:
    return re.sub(r"[\s\-]", "", s).lower()


def verify_derivative_clean(
    derivative_bytes: bytes, forbidden_values: list[str], *, reocr: bool = True
) -> dict:
    """Checks that no forbidden value is recoverable. Reports categories, never values.

    Checks: (1) PDF text layer via pypdf, (2) document info and XMP metadata, (3) raw bytes
    (plain, whitespace-stripped, UTF-16, hex), (4) fonts / annotations / attachments present,
    (5) image EXIF/PNG text chunks, (6) re-OCR of the rendered pixels.
    """
    findings: list[str] = []
    forb = [f for f in forbidden_values if f and f.strip()]
    compact_forb = [_compact(f) for f in forb]
    raw = derivative_bytes
    is_pdf = raw[:5] == b"%PDF-"
    texts: list[str] = []

    def check_text(label: str, text: str) -> None:
        c = _compact(text)
        if any(f in c for f in compact_forb):
            findings.append(label)

    if is_pdf:
        from pypdf import PdfReader

        r = PdfReader(io.BytesIO(raw))
        for i, pg in enumerate(r.pages):
            t = pg.extract_text() or ""
            texts.append(t)
            if t.strip():
                findings.append(f"text_layer_present:p{i + 1}")
            check_text(f"forbidden_in_text_layer:p{i + 1}", t)
            res = pg.get("/Resources") or {}
            if res.get("/Font"):
                findings.append(f"font_resources:p{i + 1}")
            if pg.get("/Annots"):
                findings.append(f"annotations:p{i + 1}")
        meta = r.metadata or {}
        for k, v in dict(meta).items():
            if k not in ("/Producer",) and str(v).strip():
                findings.append(f"metadata_field:{k}")
            check_text(f"forbidden_in_metadata:{k}", str(v))
        root = r.trailer["/Root"]
        if "/Metadata" in root:
            findings.append("xmp_metadata_present")
        if "/Names" in root or "/AcroForm" in root or "/OpenAction" in root:
            findings.append("names_or_forms_present")
    else:
        from PIL import Image

        im = Image.open(io.BytesIO(raw))
        if im.getexif() or any(k for k in im.info if k not in ("dpi", "gamma", "srgb")):
            findings.append("image_metadata_present")
        for k, v in im.info.items():
            check_text(f"forbidden_in_image_info:{k}", str(v))
    for f in forb:
        for enc in (f, f.replace(" ", "")):
            for b in (enc.encode("utf-8"), enc.encode("utf-16-le"), enc.encode("utf-16-be")):
                if b in raw:
                    findings.append("forbidden_in_raw_bytes")
                if b.hex().encode() in raw.lower():
                    findings.append("forbidden_in_raw_bytes_hex")
    if reocr:
        try:
            engines = _engines()
        except RedactionError:
            findings.append("reocr_unavailable")
            engines = []
        ext = "pdf" if is_pdf else "png"
        for idx, img in _render_pages(f"x.{ext}", raw):
            for _, items in _ocr_items(img, engines):
                text = "\n".join(" ".join(w.text for w in row) for row in _line_groups(items))
                check_text(f"forbidden_in_pixels:p{idx + 1}", text)
    return {"clean": not findings, "findings": sorted(set(findings))}
