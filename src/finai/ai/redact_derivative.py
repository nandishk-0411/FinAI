"""Irreversibly redacted derivatives of uploaded documents, for the officer portal.

The derivative is built from PIXELS: every page is rasterised, sensitive regions are painted over
with opaque boxes IN the pixel buffer, and a NEW image-only PDF (or PNG) is written from those
pixels. The original file, its text layer, fonts, annotations, XMP and EXIF are never copied, so
nothing under a box can be recovered by selecting text, editing the PDF or reading metadata.

What is boxed: Aadhaar numbers, phone numbers, emails, and PAN numbers that are not the business's
own PAN (the same detector as the privacy shield, `finai.agent1.redact.detect`). Regions come from
OCR word boxes (Tesseract words and/or RapidOCR segments) and, for digital PDFs, the text layer's
character boxes. The result is then RE-OCR'd; any sensitive text still readable is boxed too, and if
anything remains the report says `status="needs_manual_redaction"` and the caller must withhold it.

API: `make_redacted_derivative(name, data, *, business_pan) -> (bytes, media_type, report)` and
`verify_derivative_clean(derivative_bytes, forbidden_values) -> dict`. Reports hold counts and page
numbers, never the redacted values.
"""

from __future__ import annotations

import io
import re
from dataclasses import dataclass, field

from finai.agent1.redact import detect
from finai.agent1.shield import LABELED_NAME
from finai.ai.ocr import OcrLine, OcrUnavailable, RapidOcrEngine, TesseractEngine, find_tesseract
from finai.pii import sensitive_spans

MAX_PIXELS = 40_000_000
DPI = 200
PAD = 6  # pixels added around each box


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


def _sensitive(text: str, business: frozenset[str]) -> list[tuple[str, int, int]]:
    """The packet detector plus the free-text one (glued, spaced, OCR-mangled) and labelled names.
    The business's own PAN and GSTIN stay readable."""
    out = list(detect(text, business))
    for cat, a, b in sensitive_spans(text):
        value = re.sub(r"\s", "", text[a:b]).upper()
        if cat == "gstin" or (cat == "pan" and value in business):
            continue
        out.append((cat, a, b))
    out += [("name", m.start(2), m.end(2)) for m in LABELED_NAME.finditer(text)]
    return out


def _spans_to_boxes(items: list[OcrLine], business: frozenset[str]):
    """Yield (category, normalised box) for every sensitive match across the items of a line."""
    for row in _line_groups(items):
        text, owners = "", []
        for wd in row:
            if text:
                text += " "
                owners.append(None)
            text += wd.text
            owners += [wd] * len(wd.text)
        for cat, a, b in _sensitive(text, business):
            touched = {id(o): o for o in owners[a:b] if o is not None}.values()
            for o in touched:
                yield cat, o.bbox  # the whole OCR word/segment: over-covering is the safe side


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
    if not out:  # nothing looked at the page: "no boxes" would mean "serve it unredacted"
        raise RedactionError("No OCR engine could read the page.")
    return out


def _engines() -> list:
    eng: list = []
    if find_tesseract():
        eng.append(TesseractEngine())
    try:
        r = RapidOcrEngine()
        r._load()
        eng.append(r)
    except OcrUnavailable:
        pass
    if not eng:
        raise RedactionError("No OCR engine available to locate sensitive regions.")
    return eng


def _pdf_char_boxes(data: bytes, idx: int, w: int, h: int, business: frozenset[str]):
    """Boxes for sensitive matches in a digital PDF's text layer (exact, no OCR needed)."""
    import pypdfium2 as pdfium

    pdf = pdfium.PdfDocument(data)
    try:
        page = pdf[idx]
        pw, ph = page.get_size()
        tp = page.get_textpage()
        text = tp.get_text_range()
        found = []
        # same length as `text`, so spans index pdfium characters one to one
        flat = text.replace("\r", " ").replace("\n", " ")
        for cat, a, b in _sensitive(flat, business):
            for k in range(a, b):
                lft, bot, rgt, top = tp.get_charbox(k)  # PDF coordinates, origin bottom-left
                found.append((cat, (lft / pw, 1 - top / ph, rgt / pw, 1 - bot / ph)))
        return found, bool(text.strip())
    finally:
        pdf.close()


def _paint(img, boxes: list[tuple[int, int, int, int]]):
    from PIL import ImageDraw

    d = ImageDraw.Draw(img)
    for x0, y0, x1, y1 in boxes:
        d.rectangle((x0 - PAD, y0 - PAD, x1 + PAD, y1 + PAD), fill=(0, 0, 0))


def _scan_page(img, engines, business) -> list[tuple[str, tuple]]:
    hits = []
    for _, items in _ocr_items(img, engines):
        hits += list(_spans_to_boxes(items, business))
    return hits


def _render_pages(name: str, data: bytes):
    from PIL import Image, ImageOps

    ext = name.lower().rsplit(".", 1)[-1]
    if ext == "pdf":
        import pypdfium2 as pdfium

        pdf = pdfium.PdfDocument(data)
        try:
            for i in range(len(pdf)):
                w, h = pdf[i].get_size()
                scale = min(DPI / 72, (MAX_PIXELS / max(w * h, 1)) ** 0.5)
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
    name: str, data: bytes, *, business_pan: str | None = None
) -> tuple[bytes, str, dict]:
    """Returns (bytes, media_type, report). PDF in -> image-only PDF out; image in -> PNG out."""
    business = frozenset({business_pan.upper()} if business_pan else ())
    engines = _engines()
    rep = Report(engines=[e.name for e in engines])
    is_pdf = name.lower().endswith(".pdf")
    pages = []
    for idx, img in _render_pages(name, data):
        w, h = img.size
        boxes: list[tuple[str, tuple]] = []
        if is_pdf:
            try:
                tl, has_text = _pdf_char_boxes(data, idx, w, h, business)
                boxes += tl
                rep.text_layer_present = rep.text_layer_present or has_text
            except Exception:  # noqa: BLE001 - OCR below still runs
                pass
        boxes += _scan_page(img, engines, business)
        for cat, _b in boxes:
            rep.boxes[cat] = rep.boxes.get(cat, 0) + 1
        _paint(img, [_px(b, w, h) for _, b in boxes])
        for _ in range(2):  # re-OCR the painted page; box whatever is still readable
            again = _scan_page(img, engines, business)
            if not again:
                break
            for cat, _b in again:
                rep.boxes[cat] = rep.boxes.get(cat, 0) + 1
            _paint(img, [_px(b, w, h) for _, b in again])
        if _scan_page(img, engines, business):
            rep.residual_pages.append(idx + 1)
        pages.append(img)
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
