"""QR codes on a document: does the code say the same as the print?

- What a code contains is never stored, shown, logged or sent to an agent. Only the outcome is kept:
  which printed details agree and which differ.
- Agreement is between two parts of the same paper, made by whoever made the paper. It is not a check
  with the issuer, and the digital signature in an official e-invoice code is NOT verified here.
- A web address in a code is never opened. A code on an Aadhaar card is never read.
- A badly damaged code may not be noticed at all, so "no code found" is never claimed.
"""

from __future__ import annotations

import base64
import io
import json
import logging
import re
import time
from difflib import SequenceMatcher

from finai.agent1.reader import CANNOT_READ, is_injection
from finai.agent2.identifiers import gstin_checksum_ok, gstin_format_ok
from finai.ai.fields import ExtractedField, QrCode
from finai.smart_checker import _date, _num

log = logging.getLogger("finai.qr")

SECONDS = 40.0  # for one document; reading its text must not wait longer for this
_GSTIN = re.compile(r"\b\d{2}[A-Z]{5}\d{4}[A-Z][A-Z0-9]Z[A-Z0-9]\b")
_PAN = re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b")
_UDYAM = re.compile(r"\bUDYAM-[A-Z]{2}-\d{2}-\d{7}\b")
# key in the code (lower case, letters only) -> (what it is called for a person, printed field names)
_KEYS = {
    "gstin": "GSTIN",
    "sellergstin": "GSTIN",
    "pan": "PAN",
    "udyam": "Udyam number",
    "docno": "invoice number",
    "invoiceno": "invoice number",
    "docdt": "invoice date",
    "invoicedate": "invoice date",
    "totinvval": "total",
    "total": "total",
    "legalname": "business name",
}
_PRINTED = {
    "GSTIN": ("gstin",),
    "PAN": ("pan",),
    "Udyam number": ("udyam_number",),
    "invoice number": ("invoice_no", "invoice_number"),
    "invoice date": ("invoice_date",),
    "total": ("total", "invoice_total", "grand_total"),
    "business name": ("legal_name", "business_name", "trade_name"),
}
_LOOKALIKE = str.maketrans("OQISBZG", "0015826")  # letters that a scan turns into digits


def _images(name: str, data: bytes):
    from finai.ai.docread import PAGE_PIXELS, _render_pdf_page

    if name.lower().endswith(".pdf"):
        import pypdfium2 as pdfium

        pdf = pdfium.PdfDocument(data)
        try:
            pages = len(pdf)
        finally:
            pdf.close()
        for i in range(pages):
            yield i + 1, _render_pdf_page(data, i, 200)
        return
    from PIL import Image, ImageOps

    img = ImageOps.exif_transpose(Image.open(io.BytesIO(data))).convert("L")
    if img.width * img.height > PAGE_PIXELS:
        img.thumbnail((3000, 3000))
    yield 1, img


def _codes(img, deadline: float) -> tuple[list[str], bool]:
    """(texts, a code was seen that could not be read). Enlarging reads small or noisy codes."""
    import cv2
    import numpy as np

    gray = np.array(img.convert("L"))
    found: dict[str, None] = {}  # in order, each text once
    most = attempts = 0  # codes seen in one attempt; attempts that saw any
    for n, (det, scale) in enumerate(
        (
            (cv2.QRCodeDetectorAruco(), 1),
            (cv2.QRCodeDetectorAruco(), 1.5),
            (cv2.QRCodeDetector(), 2),
            (cv2.QRCodeDetectorAruco(), 3),
        )
    ):
        if n >= 2 and found and len(found) >= most:
            break  # two looks at every page, because one attempt can miss a second code
        if time.monotonic() > deadline or gray.size * scale * scale > 40_000_000:
            break
        page = cv2.resize(gray, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
        try:
            _, texts, points, _ = det.detectAndDecodeMulti(page)
        except (cv2.error, UnicodeDecodeError):
            continue
        found.update(dict.fromkeys(t for t in texts if t))
        if points is not None and len(points):
            most, attempts = max(most, len(points)), attempts + 1
    # seen in one attempt only may be a pattern that looks like a code
    return list(found), most > len(found) and attempts >= 2


def _details(text: str) -> dict[str, str]:
    """The comparable details in a code: plain JSON, the body of a signed token, or bare text."""
    body = text.strip()
    if re.fullmatch(r"[\w-]+\.[\w-]+\.[\w-]*", body):  # a signed token: read, signature not checked
        part = body.split(".")[1]
        try:
            body = base64.urlsafe_b64decode(part + "=" * (-len(part) % 4)).decode("utf-8")
        except ValueError:
            return {}
    try:
        obj = json.loads(body)
        if isinstance(obj, dict) and isinstance(obj.get("data"), str):
            obj = json.loads(obj["data"])
    except (ValueError, RecursionError):
        obj = None
    if isinstance(obj, dict):
        out: dict[str, str] = {}
        for k, v in obj.items():
            what = _KEYS.get(re.sub(r"[^a-z]", "", str(k).lower()))
            if what and isinstance(v, str | int | float) and str(v).strip():
                out.setdefault(what, str(v).strip()[:200])
        return out
    out = {}
    for what, rx in (("GSTIN", _GSTIN), ("Udyam number", _UDYAM), ("PAN", _PAN)):
        if m := rx.search(body.upper()):
            out[what] = m[0]
    return out


def _same(what: str, code: str, printed: str) -> bool | None:
    """True or False; None when the print was not read well enough to say."""
    if what == "total":
        a, b = _num(code), _num(printed)
        return None if a is None or b is None else a == b
    if what == "invoice date":
        a, b = _date(code), _date(printed)
        return None if a is None or b is None else a == b
    if what == "business name":
        if re.search(r"[\[\]*█]", printed):  # masked before it was stored
            return None
        a, b = (re.sub(r"[^a-z0-9]", "", s.lower()) for s in (code, printed))
        if len(a) < 4 or len(b) < 4:
            return None
        r = SequenceMatcher(None, a, b).ratio()
        return True if r >= 0.9 else False if r < 0.75 else None
    a, b = (re.sub(r"[^A-Z0-9]", "", s.upper()) for s in (code, printed))
    if not a or not b:
        return None
    if a.translate(_LOOKALIKE) == b.translate(_LOOKALIKE):
        return True
    if what == "GSTIN" and not (gstin_format_ok(b) and gstin_checksum_ok(b)):
        return None  # the print was misread, or its own check already reports it
    return False


def compare(text: str, page: int, fields: list[ExtractedField]) -> QrCode:
    if is_injection(text):
        return QrCode(page=page, result="instructions")
    agrees, differs, evidence = [], [], []
    for what, value in _details(text).items():
        printed = [
            f
            for f in fields
            if f.name in _PRINTED[what] and f.observed != CANNOT_READ and not f.suspected_injection
        ]
        results = [(f, _same(what, value, f.normalized or f.observed)) for f in printed]
        if any(r is True for _, r in results):
            agrees.append(what)
            evidence += [f.evidence.evidence_id for f, r in results if r is True]
        elif results and all(r is False for _, r in results):
            differs.append(what)
            evidence += [f.evidence.evidence_id for f, _ in results]
    result = "differs" if differs else "agrees" if agrees else "not_comparable"
    return QrCode(
        page=page,
        result=result,
        agrees=agrees,
        differs=differs,
        evidence_ids=list(dict.fromkeys(evidence)),
    )


def inspect(
    name: str, data: bytes, fields: list[ExtractedField], *, restricted: bool = False
) -> list[QrCode]:
    """Never raises: a paper whose code cannot be examined is still read."""
    if restricted or not name.lower().endswith((".pdf", ".png", ".jpg", ".jpeg")):
        return []
    out: list[QrCode] = []
    started = time.monotonic()
    try:
        for page, img in _images(name, data):
            if time.monotonic() - started > SECONDS:
                break
            texts, unread = _codes(img, started + SECONDS)
            out += [compare(t, page, fields) for t in texts[:5]]
            if unread:
                out.append(QrCode(page=page, result="unreadable"))
    except Exception as e:  # noqa: BLE001 - optional step on an untrusted file; no content in the log
        log.warning("QR step stopped (%s)", type(e).__name__)
    return out
