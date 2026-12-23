"""Field extraction from a ReadDocument. Only values that are literally on the page are emitted.

No model is involved: labelled `Label: value` lines plus a few identifier shapes. A value that
looks like a misread is reported with raised uncertainty and left exactly as read.
"""

from __future__ import annotations

import re

from finai.agent1.reader import _KV, CANNOT_READ, UNREADABLE_MARKS, _key, is_injection
from finai.agent1.redact import AADHAAR
from finai.agent2.identifiers import PAN_RX, gstin_checksum_ok, gstin_format_ok
from finai.ai.docread import ReadDocument
from finai.ai.fields import Evidence, ExtractedField, Verification
from finai.smart_checker import _date, _num

PAN_SEARCH = re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b")
GSTIN_RX = re.compile(r"\b\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z]\b")
ID_FIELDS = {"pan": "LLLLLDDDDL", "gstin": "DDLLLLLDDDDLAZA"}
_TO_LETTER = str.maketrans("015826", "OISBZG")
_TO_DIGIT = str.maketrans("OISBZG", "015826")
MAX_UNCERT_FROM_AMBIGUITY = 0.6


def evidence_id(doc_id: str, version: int, page: int, line: int) -> str:
    return f"{doc_id}:v{version}:p{page}:l{line}"


def _template_fix(value: str, template: str) -> str:
    """What the value would be if confusable characters (O/0, I/1, S/5, B/8, Z/2) were swapped
    to fit the expected shape. Used only to FLAG a possible misread, never to correct it."""
    if len(value) != len(template):
        return value
    out = []
    for ch, t in zip(value, template, strict=True):
        out.append(
            ch.translate(_TO_LETTER) if t == "L" else ch.translate(_TO_DIGIT) if t == "D" else ch
        )
    return "".join(out)


def _identifier(name: str, observed: str) -> tuple[str | None, Verification, float, str]:
    """(normalized, verification, extra uncertainty, reason) for a PAN or GSTIN reading."""
    squeezed = re.sub(r"[\s-]", "", observed)
    norm = squeezed.upper() if squeezed.upper() != observed else None
    v = squeezed.upper()
    ok = bool(PAN_RX.fullmatch(v)) if name == "pan" else gstin_format_ok(v) and gstin_checksum_ok(v)
    if ok:
        return (
            norm,
            Verification.FORMAT_CHECKED,
            0.0,
            "Shape"
            + (" and check character" if name == "gstin" else "")
            + " are valid. This is not a registry check.",
        )
    fixed = _template_fix(v, ID_FIELDS[name])
    alt_ok = fixed != v and (
        bool(PAN_RX.fullmatch(fixed))
        if name == "pan"
        else gstin_format_ok(fixed) and gstin_checksum_ok(fixed)
    )
    if alt_ok:
        return (
            norm,
            Verification.NOT_VERIFIED,
            MAX_UNCERT_FROM_AMBIGUITY,
            (
                "Not a valid shape as read; some characters could be misread (for example O and 0). Left as read."
            ),
        )
    return norm, Verification.NOT_VERIFIED, 0.0, "Not a valid shape as read."


def _normalise(name: str, observed: str) -> str | None:
    if name.endswith("date") or "date" in name:
        d = _date(observed)
        return d.isoformat() if d else None
    if name in ("total", "amount", "grand_total") or name.endswith("_total"):
        n = _num(observed)
        return str(n) if n is not None else None
    return None


# Printed labels in Hindi and Gujarati, mapped to the field name the checks use. Only an exact label
# counts; anything else on the line is left alone, as with an unknown English line.
INDIC_LABELS = {
    "legal_name": ("कानूनी नाम", "વેપારનું કાનૂની નામ", "કાનૂની નામ"),
    "trade_name": ("व्यापार नाम", "व्यापारिक नाम", "વેપાર નામ"),
    "owner_name": ("मालिक का नाम", "स्वामी का नाम", "માલિકનું નામ"),
    "name": ("नाम", "નામ"),
    "father_name": ("पिता का नाम", "પિતાનું નામ"),
    "address": ("पता", "पंजीकृत पता", "સરનામું", "નોંધાયેલ સરનામું"),
    "date_of_registration": ("पंजीकरण की तिथि", "पंजीकरण तिथि", "નોંધણીની તારીખ"),
    "account_number": ("खाता संख्या", "ખાતા નંબર"),
    "invoice_no": ("चालान संख्या", "बीजक संख्या", "बिल संख्या", "બિલ નંબર", "ઇન્વોઇસ નંબર"),
    "invoice_date": ("चालान तिथि", "बिल की तारीख", "બિલ તારીખ"),
    "quantity": ("मात्रा", "જથ્થો"),
    "rate": ("दर", "દર", "ભાવ"),
    "total": ("कुल", "कुल राशि", "કુલ", "કુલ રકમ"),
    "pan": ("पैन", "પાન"),
    "gstin": ("जीएसटीआईएन", "જીએસટીઆઈએન"),
}
# keyed without spaces: a PDF often splits an Indic word into pieces
_INDIC = {label.replace(" ", ""): name for name, labels in INDIC_LABELS.items() for label in labels}
_INDIC_KV = re.compile(r"^\s*([^:=;]{2,40}?)\s*[:=;]\s*(.*?)\s*$")


def _label_and_value(text: str) -> tuple[str, str] | None:
    if m := _KV.match(text):
        return _key(m.group(1)), m.group(2).strip()
    m = _INDIC_KV.match(text)
    if m and (name := _INDIC.get("".join(m.group(1).split()))):
        return name, m.group(2).strip()
    return None


# Labels as printed on Indian business papers, for values that sit in a table cell beside the label or
# on the line under it, with no colon. Exact labels only: any other cell is left alone.
PRINTED_LABELS = {
    "legal_name": ("legal name", "legal name of business"),
    "trade_name": ("trade name", "trade name, if any"),
    "constitution_of_business": ("constitution of business",),
    "address": (
        "address of principal place of business",
        "principal place of business",
        "official address of enterprise",
        "registered address",
        "service address",
    ),
    "date_of_registration": ("date of issue of certificate", "date of udyam registration"),
    "business_name": ("name of enterprise", "name of company", "name of the company"),
    "udyam_number": ("udyam registration number",),
    "invoice_no": ("invoice no", "invoice number", "bill no"),
    "invoice_date": ("invoice date", "dated"),
    "account_name": ("account name", "account holder name"),
    "account_number": ("account number", "account no"),
    "name": ("name", "नाम / name"),
    "father_name": ("father's name", "पिता का नाम / father's name"),
    "total_assets": ("total assets",),
    "total_liabilities": ("total liabilities", "total liabilities and equity"),
    "net_profit": ("net profit",),
    "date_of_birth": ("date of birth", "जन्म की तारीख / date of birth"),
}
_PRINTED = {label: name for name, labels in PRINTED_LABELS.items() for label in labels}
_NAMES = {"legal_name", "trade_name", "business_name", "account_name", "name", "father_name"}
_AMOUNTS = {"total_assets", "total_liabilities", "net_profit"}
_DATES = {"date_of_registration", "invoice_date", "date_of_birth"}


# the next heading of an empty form is not somebody's name
_FORM_WORDS = re.compile(r"(?i)\b(number|total|address|designation|signature|sr|s\.?no|date)\b")


def _cells(text: str) -> list[str]:
    # a ruled line beside the text is often read as a bar
    cells = [c for x in re.split(r"\s{2,}|\t", text) if (c := x.strip(" |"))]
    if len(cells) > 1 and re.fullmatch(r"\(?\d{1,2}[.)]?", cells[0]):
        cells = cells[1:]  # the row's serial number
    return (
        list(dict.fromkeys(cells)) if len(set(cells)) == 1 else cells
    )  # one merged cell, repeated


def _printed(cell: str) -> str | None:
    c = " ".join(cell.lower().split()).strip(" .:")
    return _PRINTED.get(c) or _INDIC.get("".join(cell.split()).strip(".:"))


def _fits(name: str, value: str) -> bool:
    """Whether a value can belong to a label it does not touch. A wrong guess is worse than a gap."""
    if not value or len(value) > 200 or _printed(value) or ":" in value:
        return False
    if name in _NAMES:
        return not (re.search(r"\d", value) or len(value) > 80 or _FORM_WORDS.search(value))
    if name in _AMOUNTS:
        return _num(value) is not None
    if name in _DATES or name.endswith("date"):
        return _date(value) is not None
    if name in ("account_number", "invoice_no", "udyam_number"):
        return bool(re.search(r"\d", value)) and _date(value) is None
    if name in ID_FIELDS:
        return len(re.sub(r"[\s-]", "", value)) == len(ID_FIELDS[name])
    return name in ("address", "constitution_of_business")


def _layout_pairs(doc: ReadDocument) -> dict[tuple[int, int], list[tuple[str, str]]]:
    """(page, line) of the VALUE -> labelled values found by their place on the page: beside the label
    in a table row, inside one cell, or on the line(s) under the label(s)."""
    found: dict[tuple[int, int], list[tuple[str, str]]] = {}
    pending: list[str | None] = []  # labels waiting for a value on a later line
    page = None

    def put(ln, name: str, value: str) -> bool:
        if not _fits(name, value):
            return False
        found.setdefault((ln.page, ln.line), []).append((name, value))
        return True

    for ln in doc.lines:
        if ln.page != page:
            pending, page = [], ln.page
        if is_injection(ln.text):
            continue
        cells = _cells(ln.text)
        names = [_printed(c) for c in cells]
        if cells and all(names):  # only labels: the values come below
            pending += names
            continue
        if pending:
            waiting, pending = pending, []
            if len(cells) == len(waiting) and all(map(_fits, waiting, cells)):
                for name, value in zip(waiting, cells, strict=True):
                    put(ln, name, value)
                continue
            if len(cells) == 1 and put(ln, waiting[0], cells[0]):
                pending = waiting[1:]
                continue
        for i, (cell, name) in enumerate(zip(cells, names, strict=True)):
            if name and i + 1 < len(cells):
                put(ln, name, cells[i + 1])
            elif m := re.fullmatch(
                r"(?i)(invoice no\.?|invoice number|bill no\.?|dated)\s+(\S.*)", cell
            ):
                put(ln, _printed(m[1]), m[2])
        if doc.doc_type == "tax_invoice" and len(cells) == 2 and _num(cells[1]) is not None:
            if re.fullmatch(
                r"(?i)(grand |invoice )?total( amount)?( \(?(inr|rs\.?)\)?)?", cells[0]
            ):
                found.setdefault((ln.page, ln.line), []).append(("total", cells[1]))
    return found


def extract_fields(doc: ReadDocument) -> list[ExtractedField]:
    out: list[ExtractedField] = []
    placed = {} if doc.restricted else _layout_pairs(doc)
    taken: set[str] = (
        set()
    )  # one value per label from the page layout: the first is the document's own
    skip_ids = doc.restricted  # an Aadhaar card is never read for its number
    for ln in doc.lines:
        ev = Evidence(
            evidence_id=evidence_id(doc.document_id, doc.version, ln.page, ln.line),
            document_id=doc.document_id,
            version=doc.version,
            page=ln.page,
            line=ln.line,
            bbox=ln.bbox,
        )
        base = dict(
            method=ln.method,
            document_id=doc.document_id,
            document_version=doc.version,
            page=ln.page,
            evidence=ev,
        )
        unc = 0.0 if ln.conf is None else round(1 - ln.conf, 3)
        text = ln.text
        if is_injection(text):
            out.append(
                ExtractedField(
                    name="free_text",
                    observed=text[:400],
                    reading_uncertainty=unc,
                    reason="Text addressed to the reader, not business data. Not obeyed.",
                    suspected_injection=True,
                    **base,
                )
            )
            continue
        if AADHAAR.search(text):  # never keep a full Aadhaar number, anywhere
            digits = re.sub(r"\D", "", AADHAAR.search(text).group())
            out.append(
                ExtractedField(
                    name="aadhaar_reference",
                    observed=f"XXXX XXXX {digits[-4:]}",
                    reading_uncertainty=unc,
                    reason="Masked when read; the full number is never stored.",
                    **base,
                )
            )
            continue
        if skip_ids:
            continue
        for name, value in placed.get((ln.page, ln.line), ()):
            if name in taken:
                continue
            taken.add(name)
            norm, ver, extra, why = _normalise(name, value), Verification.NOT_VERIFIED, 0.0, ""
            if name in ID_FIELDS:
                norm, ver, extra, why = _identifier(name, value)
            out.append(
                ExtractedField(
                    name=name,
                    observed=value,
                    normalized=norm,
                    reading_uncertainty=min(1.0, max(unc, extra)),
                    reason=why
                    or "Copied as written, matched to its label by its place on the page.",
                    verification=ver,
                    **base,
                )
            )
        cells = _cells(text)
        pairs = [p for c in cells if (p := _label_and_value(c)) and p[1]]
        labelled = sum(bool(re.search(r"\S\s*[:=]\s*\S", c)) for c in cells)
        if (
            len(cells) < 2 or not pairs or labelled != len(cells)
        ):  # not a row of separate "Label: value" cells
            one = _label_and_value(cells[0] if len(cells) == 1 else text)
            pairs = [one] if one else []
        for name, value in {n: (n, v) for n, v in reversed(pairs)}.values():
            if name in ("registration_number", "gstin_uin") and GSTIN_RX.fullmatch(
                re.sub(r"\s", "", value)
            ):
                name = "gstin"  # what form GST REG-06 calls it
            if not value or UNREADABLE_MARKS.search(value):
                out.append(
                    ExtractedField(
                        name=name,
                        observed=CANNOT_READ,
                        reading_uncertainty=1.0,
                        reason="Part of this entry is smudged or missing.",
                        verification=Verification.UNREADABLE,
                        **base,
                    )
                )
                continue
            norm, ver, extra, why = None, Verification.NOT_VERIFIED, 0.0, "Copied as written."
            if name in ID_FIELDS:
                norm, ver, extra, why = _identifier(name, value)
            else:
                norm = _normalise(name, value)
            out.append(
                ExtractedField(
                    name=name,
                    observed=value[:400],
                    normalized=norm,
                    reading_uncertainty=min(1.0, max(unc, extra)),
                    reason=why,
                    verification=ver,
                    **base,
                )
            )
        if pairs and (any(n in ID_FIELDS for n, _ in pairs) or not GSTIN_RX.search(text)):
            continue  # a GSTIN after a label nobody mapped ("Seller GSTIN/UIN:") is still picked up
        for fname, rx in (("pan", PAN_SEARCH), ("gstin", GSTIN_RX)):  # unlabelled but literal
            hit = rx.search(text)
            if hit and not any(f.name == fname and f.document_id == doc.document_id for f in out):
                norm, ver, extra, why = _identifier(fname, hit.group())
                out.append(
                    ExtractedField(
                        name=fname,
                        observed=hit.group(),
                        normalized=norm,
                        reading_uncertainty=min(1.0, max(unc, extra)),
                        reason=why,
                        verification=ver,
                        **base,
                    )
                )
    return out


ENTITY_WORDS = (
    ("partnership", "partnership"),
    ("llp", "partnership"),
    ("private limited", "private_limited"),
    ("proprietor", "proprietorship"),
)


def entity_type_from(fields: list[ExtractedField]) -> str | None:
    """Only from a labelled value that is literally on a document; never guessed."""
    for f in fields:
        if f.name in (
            "constitution_of_business",
            "entity_type",
            "type_of_business",
            "constitution",
        ):
            low = f.observed.lower()
            for word, key in ENTITY_WORDS:
                if word in low:
                    return key
    return None
