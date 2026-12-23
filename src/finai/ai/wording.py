"""Internal codes to plain words. One place, so no portal or report shows `pan_card` or `CASE_1`."""

from __future__ import annotations

import re

TYPE_LABEL = {
    "pan_card": "PAN card",
    "gst_certificate": "GST certificate",
    "bank_statement": "bank statement",
    "partnership_deed": "partnership deed",
    "tax_invoice": "tax invoice",
    "shop_act_licence": "Shop Act licence",
    "balance_sheet": "balance sheet",
    "profit_and_loss": "profit and loss statement",
    "itr": "income tax return",
    "aadhaar": "Aadhaar",
    "udyam_registration": "Udyam registration",
    "incorporation_certificate": "certificate of incorporation",
    "address_proof": "address proof",
    "unknown": "document",
}
_ACRONYMS = {"pan": "PAN", "gst": "GST", "gstin": "GSTIN", "kyc": "KYC", "ocr": "OCR", "qr": "QR"}
# snake_case words, but not when they are part of a filename, path or id
_CODE = re.compile(r"(?<![\w./:-])[a-z]+(?:_[a-z0-9]+)+(?!\w|[.:/-]\w)")
_CASE = re.compile(r"\b(?:case\s+)?CASE_\d+\b")
_PSEUDONYM = re.compile(r"\b(PERSON|ORG|ADDRESS)_([A-Z]+)\b")
_WHO = {"PERSON": "Person", "ORG": "Organisation", "ADDRESS": "Address"}
_REFS = re.compile(r"\s*[(\[](?:E\d+|C-\d+)(?:,\s*(?:E\d+|C-\d+))*[)\]]")


def label(code: str) -> str:
    """`pan_card` -> `PAN card`, `invoice_no` -> `invoice no`."""
    return TYPE_LABEL.get(code) or " ".join(_ACRONYMS.get(w, w) for w in code.split("_"))


def count(n: int, thing: str) -> str:
    """`1 file`, `2 files`."""
    return f"{n} {thing}" + ("" if n == 1 else "s")


def listed(items: list[str]) -> str:
    """`a`, `a and b`, `a, b and c`."""
    return " and ".join(x for x in (", ".join(items[:-1]), *items[-1:]) if x)


def sentence(text: str) -> str:
    return text[:1].upper() + text[1:]


def plain(text: str) -> str:
    """Prose written by a model (or by a rule) without internal codes. Filenames are left alone."""
    t = _REFS.sub("", text)
    t = _CASE.sub(
        lambda m: "This case" if re.search(r"(?:^|[.!?]\s+)$", t[: m.start()]) else "this case", t
    )
    t = _PSEUDONYM.sub(lambda m: f"{_WHO[m[1]]} {m[2]}", t)
    return sentence(_CODE.sub(lambda m: label(m[0]), t))
