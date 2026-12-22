"""Server-generated redacted derivatives for the officer portal.

Officers normally see ONLY these. The output is image-only (pages are rasterised, sensitive areas
are painted over in the pixels, no text layer, no metadata); masking is never CSS or a client-side
overlay. A document-processing agent may provide `finai.ai.redact_derivative.make_redacted_derivative`;
if it is importable it is used, otherwise the conservative local fallback below runs. When the
fallback is unsure where text sits (scan with no usable positions, rotated page) it withholds the
whole page rather than guess. Originals are never returned by this module's endpoint.
"""

from __future__ import annotations

import hashlib
import io
import re
from datetime import UTC, datetime
from pathlib import Path

from finai.agent1.redact import AADHAAR, EMAIL, PAN, PHONE, detect
from finai.agent1.shield import LABELED_NAME
from finai.ids import opaque_id
from finai.pii import mask_spans

IMAGE_EXT = {".png", ".jpg", ".jpeg"}
TOKEN = re.compile(r"\[(?:AADHAAR|PHONE|EMAIL|NAME|PAN|GSTIN)\]")
SCALE = 1.6  # render scale over 72 dpi points
PAD = 4  # pixels of margin around every box


def _external():
    try:
        from finai.ai.redact_derivative import make_redacted_derivative  # type: ignore

        return make_redacted_derivative
    except Exception:  # noqa: BLE001 - not landed yet, or its optional deps are missing
        return None


def generator_id() -> str:
    return "redact_derivative-v2" if _external() else "local-fallback-2"  # v2: verified output


def _spans(text: str, business_pan: str | None) -> list[tuple[int, int]]:
    out = []
    for rx in (EMAIL, AADHAAR, PHONE):
        out += [(m.start(), m.end()) for m in rx.finditer(text)]
    out += [(m.start(), m.end()) for m in PAN.finditer(text) if m.group() != (business_pan or "")]
    out += [(m.start(2), m.end(2)) for m in LABELED_NAME.finditer(text)]
    return out


def _withheld(size: tuple[int, int], note: str):
    from PIL import Image, ImageDraw

    im = Image.new("RGB", size, (60, 60, 60))
    ImageDraw.Draw(im).text((24, 24), note, fill=(235, 235, 235))
    return im


def _paint(im, boxes: list[tuple[float, float, float, float]]) -> None:
    from PIL import ImageDraw

    d = ImageDraw.Draw(im)
    for x0, y0, x1, y1 in boxes:
        d.rectangle((x0 - PAD, y0 - PAD, x1 + PAD, y1 + PAD), fill=(0, 0, 0))


def _ocr_boxes(lines: list[dict], page: int, size, business_pan) -> list | None:
    """Boxes from stored (already masked) OCR lines; None when positions are unusable."""
    w, h = size
    page_lines = [ln for ln in lines if ln["page"] == page]
    boxes = []
    for ln in page_lines:
        hit = bool(TOKEN.search(ln["text"])) or bool(
            detect(ln["text"], frozenset({business_pan or ""}))
        )
        hit = hit or bool(LABELED_NAME.search(ln["text"]))
        if not hit:
            continue
        if not ln.get("bbox"):
            return None
        x0, y0, x1, y1 = ln["bbox"]
        boxes.append((x0 * w, y0 * h, x1 * w, y1 * h))
    return boxes


def _pdf_pages(data: bytes, lines: list[dict], pages_meta: dict[int, dict], business_pan):
    import pypdfium2 as pdfium

    pdf = pdfium.PdfDocument(data)
    ims, report = [], {"boxes": 0, "withheld_pages": [], "text_layer_pages": 0, "ocr_pages": 0}
    for i in range(len(pdf)):
        page = pdf[i]
        pno = i + 1
        im = page.render(scale=SCALE).to_pil().convert("RGB")
        w_pt, h_pt = page.get_size()
        tp = page.get_textpage()
        n = tp.count_chars()
        meta = pages_meta.get(pno, {})
        use_text = n > 0 and meta.get("method", "text_layer") != "ocr"
        boxes: list[tuple[float, float, float, float]] = []
        if use_text:
            report["text_layer_pages"] += 1
            text = tp.get_text_range()
            for a, b in _spans(text, business_pan):
                rows: dict[int, list[float]] = {}
                for idx in range(a, min(b, n)):
                    l, bt, r, t = tp.get_charbox(idx)
                    if r - l <= 0:
                        continue
                    key = round((bt + t) / 2 / 2)
                    cur = rows.setdefault(key, [l, bt, r, t])
                    cur[0], cur[1], cur[2], cur[3] = (
                        min(cur[0], l),
                        min(cur[1], bt),
                        max(cur[2], r),
                        max(cur[3], t),
                    )
                for l, bt, r, t in rows.values():
                    boxes.append((l * SCALE, (h_pt - t) * SCALE, r * SCALE, (h_pt - bt) * SCALE))
            # a text-layer page may still carry a scanned image: if OCR lines exist, add them
            extra = _ocr_boxes(
                [ln for ln in lines if ln.get("method") == "ocr"], pno, im.size, business_pan
            )
            if extra:
                boxes += extra
        else:
            report["ocr_pages"] += 1
            bad = meta.get("rotation_degrees") or meta.get("deskew_degrees")
            ocr = None if bad else _ocr_boxes(lines, pno, im.size, business_pan)
            has_lines = any(ln["page"] == pno for ln in lines)
            if ocr is None or not has_lines:
                im = _withheld(im.size, "Masked preview withheld for this page (position unknown).")
                report["withheld_pages"].append(pno)
                boxes = []
            else:
                boxes = ocr
        _paint(im, boxes)
        report["boxes"] += len(boxes)
        ims.append(im)
    return ims, report


def _image_pages(data: bytes, lines, pages_meta, business_pan):
    from PIL import Image

    src = Image.open(io.BytesIO(data))
    src.load()
    im = src.convert("RGB")
    report = {"boxes": 0, "withheld_pages": [], "text_layer_pages": 0, "ocr_pages": 1}
    meta = pages_meta.get(1, {})
    bad = meta.get("rotation_degrees") or meta.get("deskew_degrees")
    boxes = None if bad else _ocr_boxes(lines, 1, im.size, business_pan)
    if boxes is None or not any(ln["page"] == 1 for ln in lines):
        im = _withheld(im.size, "Masked preview withheld (text positions unknown).")
        report["withheld_pages"].append(1)
    else:
        _paint(im, boxes)
        report["boxes"] = len(boxes)
    return [im], report


def _verified(ims, business_pan: str | None, report: dict) -> None:
    """Read every painted page again. A page on which anything sensitive can still be read, or
    that cannot be checked at all, is withheld: the fallback must prove it is safe, not assume it."""
    try:
        from finai.ai.redact_derivative import _engines, _scan_page

        engines = _engines()
    except Exception:  # noqa: BLE001 - no way to check means no way to serve
        engines = None
    business = frozenset({business_pan.upper()} if business_pan else ())
    for i, im in enumerate(ims):
        if i + 1 in report["withheld_pages"]:
            continue
        try:
            clean = engines is not None and not _scan_page(im, engines, business)
        except Exception:  # noqa: BLE001
            clean = False
        if not clean:
            ims[i] = _withheld(im.size, "Masked preview withheld: it could not be proven safe.")
            report["withheld_pages"].append(i + 1)


def _assemble(ims) -> bytes:
    from pypdf import PdfWriter

    w = PdfWriter()
    for im in ims:
        buf = io.BytesIO()
        im.save(buf, "PDF", resolution=72 * SCALE)
        from pypdf import PdfReader

        w.add_page(PdfReader(io.BytesIO(buf.getvalue())).pages[0])
    w.add_metadata({})
    out = io.BytesIO()
    w.write(out)
    return out.getvalue()


def fallback_derivative(
    name: str,
    data: bytes,
    *,
    business_pan: str | None,
    lines: list[dict] | None = None,
    pages: list[dict] | None = None,
) -> tuple[bytes, str, dict]:
    ext = Path(name).suffix.lower()
    lines = lines or []
    pages_meta = {p["page"]: p for p in (pages or [])}
    base = {"generator": "local-fallback-2", "image_only": True, "metadata_stripped": True}
    if ext == ".pdf":
        ims, rep = _pdf_pages(data, lines, pages_meta, business_pan)
        _verified(ims, business_pan, rep)
        return _assemble(ims), "application/pdf", base | rep | {"pages": len(ims)}
    if ext in IMAGE_EXT:
        ims, rep = _image_pages(data, lines, pages_meta, business_pan)
        _verified(ims, business_pan, rep)
        buf = io.BytesIO()
        ims[0].save(buf, "PNG")  # a fresh image: no EXIF, no text chunks
        return buf.getvalue(), "image/png", base | rep | {"pages": 1}
    # text/JSON: masked text, never the original bytes
    from finai.agent1.shield import ShieldError, mask

    try:
        txt = mask(data.decode("utf-8", "ignore"), strict=False).text
        txt = mask_spans(txt, frozenset({"number", "email", "voter_id"}))
    except ShieldError:
        txt = "[Preview withheld: masking was uncertain.]"
    return (
        txt.encode(),
        "text/plain; charset=utf-8",
        base | {"image_only": False, "pages": 1, "boxes": 0, "withheld_pages": []},
    )


def make_derivative(
    name: str,
    data: bytes,
    *,
    business_pan: str | None,
    lines: list[dict] | None = None,
    pages: list[dict] | None = None,
) -> tuple[bytes, str, dict]:
    # Only pixels go to the image redactor; text files are masked as text (and skip its OCR start-up).
    suffix = Path(name).suffix.lower()
    ext = _external() if suffix == ".pdf" or suffix in IMAGE_EXT else None
    if ext is not None:
        try:
            out, media, rep = ext(name, data, business_pan=business_pan)
            if isinstance(rep, dict) and rep.get("status") == "needs_manual_redaction":
                raise ValueError("redactor could not clear every sensitive region")
            return (
                out,
                media,
                {**(rep if isinstance(rep, dict) else {}), "generator": "redact_derivative-v2"},
            )
        except Exception:  # noqa: BLE001 - fall through to the conservative local redactor
            pass
    return fallback_derivative(name, data, business_pan=business_pan, lines=lines, pages=pages)


def cached_derivative(
    svc, app_id: str, doc: dict, facts_ext: dict | None
) -> tuple[bytes, str, dict]:
    """The redacted derivative of one document version, generated once and kept in the database."""
    gen = generator_id()
    rows = svc.db.run(
        "SELECT * FROM derivative_cache WHERE document_id=? AND document_sha256=? AND generator=?",
        (doc["id"], doc["sha256"], gen),
    )
    if rows:
        import json

        r = rows[0]
        return (
            bytes(r["data"]),
            r["media_type"],
            json.loads(r["report_json"] or "{}") | {"cached": True},
        )
    data = svc.file_bytes(doc)
    if hashlib.sha256(data).hexdigest() != doc["sha256"]:
        raise ValueError("checksum mismatch")
    lines = (facts_ext or {}).get("read", {}).get("lines", [])
    pages = (facts_ext or {}).get("read", {}).get("pages", [])
    pans = [
        f["observed"]
        for f in (facts_ext or {}).get("fields", [])
        if f["name"] == "pan" and PAN.fullmatch(f["observed"] or "")
    ]
    pan = max(set(pans), key=pans.count) if pans else None
    out, media, rep = make_derivative(
        doc["original_filename"], data, business_pan=pan, lines=lines, pages=pages
    )
    import json

    svc.db.run(
        "INSERT INTO derivative_cache(id,application_id,document_id,document_sha256,generator,media_type,data,report_json,created_at) "
        "VALUES(?,?,?,?,?,?,?,?,?) ON CONFLICT(document_id,document_sha256,generator) DO NOTHING",
        (
            opaque_id("drv"),
            app_id,
            doc["id"],
            doc["sha256"],
            rep.get("generator", gen),
            media,
            out,
            json.dumps(rep),
            datetime.now(UTC).isoformat(),
        ),
    )
    return out, media, rep
