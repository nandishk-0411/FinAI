"""Smart checks over extracted documents. Plain Python: no model, no network.

Statuses use the shared vocabulary, never a bare "verified":
  format_checked | information_matched | externally_verified | not_verified |
  discrepancy_found | unable_to_read
`externally_verified` is reserved for an authorised data source and is never produced here. The
mock registry reports `information_matched`/`discrepancy_found` and is always marked synthetic.
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from datetime import date
from decimal import Decimal
from difflib import SequenceMatcher

from finai.agent1.reader import CANNOT_READ
from finai.agent2.identifiers import PAN_RX, gstin_check_char, gstin_checksum_ok, gstin_format_ok
from finai.agent2.registry import RegistryDataSource
from finai.ai.docread import UNCLASSIFIED_REASON, ReadDocument, only_type_unknown
from finai.ai.fields import ExtractedField, Verification
from finai.ai.wording import label, listed, sentence
from finai.smart_checker import _date, _num

V = Verification
REQUIRED_DOCS = {
    "proprietorship": ("pan_card", "gst_certificate", "bank_statement"),
    "partnership": ("pan_card", "gst_certificate", "partnership_deed", "bank_statement"),
    "private_limited": (
        "pan_card",
        "gst_certificate",
        "bank_statement",
        "incorporation_certificate",
    ),
}
REQUIRED_FIELDS = {
    "gst_certificate": ("gstin", "legal_name|business_name|trade_name"),
    "pan_card": ("pan",),
    "tax_invoice": ("invoice_no|invoice_number", "invoice_date", "total|invoice_total|grand_total"),
    "shop_act_licence": ("valid_to|valid_until|expiry_date",),
}
NEEDS_SIGNATURE = frozenset({"partnership_deed", "shop_act_licence"})
SUFFIX = re.compile(
    r"\b(m/s|pvt|private|ltd|limited|llp|and|co|company|traders|enterprises)\b|[^a-z0-9 ]"
)


@dataclass
class CheckResult:
    id: str
    kind: str
    status: V
    detail: str
    evidence_ids: list[str] = field(default_factory=list)
    synthetic: bool = False

    def dump(self) -> dict:
        d = asdict(self)
        d["status"] = self.status.value
        return d


UNCLEAR_TOTAL = "The total could not be checked: part of the table was not read clearly."


def _vals(fields: list[ExtractedField], *names: str) -> list[ExtractedField]:
    want = {n for spec in names for n in spec.split("|")}
    return [f for f in fields if f.name in want and f.observed != CANNOT_READ]


def _norm_name(s: str) -> str:
    return re.sub(r"\s+", " ", SUFFIX.sub(" ", s.lower())).strip()


def _tokens(s: str) -> set[str]:
    return {t for t in re.sub(r"[^a-z0-9 ]", " ", s.lower()).split() if len(t) > 1}


def _dec(s: str) -> Decimal | None:
    return _num(s)


def run_checks(
    docs: list[tuple[ReadDocument, list[ExtractedField]]],
    *,
    entity_type: str | None = None,
    today: date | None = None,
    registry: RegistryDataSource | None = None,
) -> list[CheckResult]:
    out: list[CheckResult] = []
    n = 0

    def add(
        kind: str, status: V, detail: str, ev: list[str] | None = None, synthetic: bool = False
    ):
        nonlocal n
        n += 1
        out.append(CheckResult(f"C-{n:02d}", kind, status, detail, ev or [], synthetic))

    today = today or date.today()
    allf = [f for _, fs in docs for f in fs]
    types = {d.doc_type for d, _ in docs if d.doc_type != "unknown"}

    # 1. completeness for the entity type
    if entity_type in REQUIRED_DOCS:
        missing = [t for t in REQUIRED_DOCS[entity_type] if t not in types]
        add(
            "document_completeness",
            V.DISCREPANCY if missing else V.MATCHED,
            ("Missing: " + ", ".join(label(t) for t in missing))
            if missing
            else "All required document types are present.",
        )
    else:
        add(
            "document_completeness",
            V.NOT_VERIFIED,
            "Entity type not provided, so required documents were not checked.",
        )

    for d, fs in docs:
        what = sentence(label(d.doc_type))
        if only_type_unknown(d.reasons, [f.observed for f in fs]):
            add("document_type", V.NOT_VERIFIED, f"{UNCLASSIFIED_REASON} A person will check it.")
        elif d.status.value in ("unreadable", "needs_review") or any(
            p.quality != "ok" for p in d.pages
        ):
            add("readability", V.UNREADABLE, f"{what}: one or more pages are hard to read.")
        planted = [f for f in fs if f.suspected_injection]
        if planted:  # ignored by every agent, but the officer must know that somebody tried
            add(
                "planted_instructions",
                V.DISCREPANCY,
                f"{what}: contains text written to steer a computer or its reader, not business "
                "information. It was ignored. Treat this document with care.",
                [f.evidence.evidence_id for f in planted],
            )
        for q in d.qr_codes:  # the code against the print of the same paper
            same, other = listed(q.agrees), listed(q.differs)
            if q.result == "instructions":
                add(
                    "planted_instructions",
                    V.DISCREPANCY,
                    f"{what}: its QR code contains text written to steer a computer or its reader. It "
                    "was ignored. Treat this document with care.",
                )
            elif q.result == "unreadable":
                add("qr_code", V.NOT_VERIFIED, f"{what}: has a QR code that could not be read.")
            elif q.result == "not_comparable":
                add(
                    "qr_code",
                    V.NOT_VERIFIED,
                    f"{what}: its QR code was read, but holds nothing that can be compared with the print.",
                )
            else:
                add(
                    "qr_code",
                    V.DISCREPANCY if q.differs else V.MATCHED,
                    f"{what}: the QR code and the print show a different {other}."
                    if q.differs
                    else f"{what}: the QR code shows the same {same} as the print. This compares two "
                    "parts of one paper; it is not a check with the issuer.",
                    q.evidence_ids,
                )
        # 8. required fields and signature
        for spec in REQUIRED_FIELDS.get(d.doc_type, ()):
            if not _vals(fs, spec):
                unread = [f for f in fs if f.name in spec.split("|") and f.observed == CANNOT_READ]
                add(
                    "required_field",
                    V.UNREADABLE if unread else V.NOT_VERIFIED,
                    f"{what}: '{label(spec.split('|')[0])}' "
                    + ("is unreadable." if unread else "was not found."),
                    [f.evidence.evidence_id for f in unread],
                )
        if d.doc_type in NEEDS_SIGNATURE and not re.search(
            r"signature|signatory|signed", d.text(), re.I
        ):
            add(
                "signature",
                V.NOT_VERIFIED,
                f"{what}: no signature block found. A signature mark cannot be confirmed from text.",
            )

    # 2/3. PAN and GSTIN
    pans = _vals(allf, "pan")
    for f in pans:
        ok = bool(PAN_RX.fullmatch(f.normalized or f.observed))
        add(
            "pan_format",
            V.FORMAT_CHECKED if ok else V.NOT_VERIFIED,
            "The PAN is in the correct format. This is not a registry check."
            if ok
            else "The PAN is not in the correct format as read.",
            [f.evidence.evidence_id],
        )
    if len({(f.normalized or f.observed) for f in pans}) > 1:
        add(
            "pan_consistency",
            V.DISCREPANCY,
            "Different PANs appear across the documents.",
            [f.evidence.evidence_id for f in pans],
        )
    for f in _vals(allf, "gstin"):
        g = f.normalized or f.observed
        if not gstin_format_ok(g):
            add(
                "gstin_format",
                V.NOT_VERIFIED,
                "The GSTIN is not in the correct format as read.",
                [f.evidence.evidence_id],
            )
        elif not gstin_checksum_ok(g):
            add(
                "gstin_checksum",
                V.DISCREPANCY,
                f"GSTIN check character should be {gstin_check_char(g[:14])} for this number.",
                [f.evidence.evidence_id],
            )
        else:
            add(
                "gstin_format",
                V.FORMAT_CHECKED,
                "The GSTIN is in the correct format and its check character is right. "
                "This is not a registry check.",
                [f.evidence.evidence_id],
            )
            for p in pans:  # 10. cross-document: the PAN embedded in the GSTIN
                if (p.normalized or p.observed) == g[2:12]:
                    add(
                        "gstin_pan_match",
                        V.MATCHED,
                        "GSTIN embeds the same PAN found on another document.",
                        [f.evidence.evidence_id, p.evidence.evidence_id],
                    )
                elif p.document_id != f.document_id:
                    add(
                        "gstin_pan_match",
                        V.DISCREPANCY,
                        "GSTIN embeds a different PAN than the PAN document.",
                        [f.evidence.evidence_id, p.evidence.evidence_id],
                    )

    # 4. dates
    for f in _vals(
        allf,
        "registration_date",
        "date_of_registration",
        "invoice_date",
        "valid_to",
        "valid_until",
        "expiry_date",
    ):
        d = _date(f.observed)
        if d is None:
            add(
                "date_readable",
                V.UNREADABLE,
                f"'{label(f.name)}' is not a readable date.",
                [f.evidence.evidence_id],
            )
        elif f.name in ("registration_date", "date_of_registration", "invoice_date") and d > today:
            add(
                "date_plausible",
                V.DISCREPANCY,
                f"'{label(f.name)}' is in the future.",
                [f.evidence.evidence_id],
            )
        elif f.name in ("valid_to", "valid_until", "expiry_date") and d < today:
            add(
                "licence_expiry",
                V.DISCREPANCY,
                "A licence validity date has passed.",
                [f.evidence.evidence_id],
            )

    # 5/6. business name and address consistency across documents
    for kind, names in (
        ("business_name", ("business_name", "legal_name", "trade_name")),
        ("address", ("address", "registered_address", "business_address")),
    ):
        vals = _vals(allf, *names)
        by_doc = {}
        for f in vals:
            by_doc.setdefault(f.document_id, f)
        if len(by_doc) >= 2:
            fl = list(by_doc.values())
            base = fl[0]
            for other in fl[1:]:
                if kind == "business_name":
                    r = SequenceMatcher(
                        None, _norm_name(base.observed), _norm_name(other.observed)
                    ).ratio()
                    same = r >= 0.9
                else:
                    a, b = _tokens(base.observed), _tokens(other.observed)
                    same = bool(a | b) and len(a & b) / len(a | b) >= 0.7
                add(
                    f"{kind}_consistency",
                    V.MATCHED if same else V.DISCREPANCY,
                    f"{kind.replace('_', ' ').title()} {'agrees' if same else 'differs'} between two documents.",
                    [base.evidence.evidence_id, other.evidence.evidence_id],
                )

    # 7. duplicates: same content under different file records
    seen: dict[str, str] = {}
    for d, _ in docs:
        key = re.sub(r"\s+", " ", d.text().lower()).strip()
        if key and key in seen and seen[key] != d.document_id:
            add("duplicate_document", V.DISCREPANCY, "Two uploads contain identical content.")
        seen[key] = d.document_id

    # 9. financial arithmetic: running totals and balance sheet
    for d, _ in docs:
        run: list[Decimal] = []
        shapes: set[int] = set()  # how many amounts each row had; 0 = its label could not be read
        for r in d.table_rows:
            amt = _dec(r.amounts[-1]) if r.amounts else None
            if amt is None:
                continue
            if re.match(
                r"(?i)\s*(sub\s*-?\s*total|(total\s+)?taxable\s+(value|amount))", r.cells[0]
            ):
                if run and abs(sum(run) - amt) > Decimal("0.01"):
                    gaps = 0 in shapes  # as below: a row read in pieces is no proof
                    add(
                        "table_total",
                        V.NOT_VERIFIED if gaps else V.DISCREPANCY,
                        UNCLEAR_TOTAL
                        if gaps
                        else f"Rows add up to {sum(run)}, but the subtotal states {amt}.",
                        [f"{d.document_id}:v{d.version}:p{r.page}:l{r.line}"],
                    )
                run, shapes = [amt], set()  # taxes below are added to the subtotal, not to the rows
            elif re.match(r"(?i)\s*(grand\s+)?total", r.cells[0]):
                if run:
                    s = sum(run)
                    ok = abs(s - amt) <= Decimal("0.01")
                    # a row without a label, or rows of different widths outside an invoice, mean the
                    # table was read with gaps: that is no proof of an error in the document
                    gaps = 0 in shapes or (
                        d.doc_type != "tax_invoice" and len(shapes | {len(r.amounts)}) > 1
                    )
                    add(
                        "table_total",
                        V.MATCHED if ok else V.NOT_VERIFIED if gaps else V.DISCREPANCY,
                        "Rows add up to the stated total."
                        if ok
                        else UNCLEAR_TOTAL
                        if gaps
                        else f"Rows add up to {s}, but the document states {amt}.",
                        [f"{d.document_id}:v{d.version}:p{r.page}:l{r.line}"],
                    )
                run, shapes = [], set()
            else:
                run.append(amt)
                # no words at all, or only the row's serial number was read as an amount
                named = any(re.search(r"[^\W\d_]", c) for c in r.cells)
                torn = not named or r.cells[0] == r.amounts[-1]
                shapes.add(0 if torn else len(r.amounts))
    assets = _vals(allf, "total_assets")
    liab = _vals(allf, "total_liabilities", "total_liabilities_and_equity")
    if assets and liab:
        a, b = _dec(assets[0].observed), _dec(liab[0].observed)
        if a is not None and b is not None:
            add(
                "balance_sheet",
                V.MATCHED if a == b else V.DISCREPANCY,
                "Assets equal liabilities and equity."
                if a == b
                else f"Assets {a} and liabilities {b} do not match.",
                [assets[0].evidence.evidence_id, liab[0].evidence.evidence_id],
            )
    for f in _vals(allf, "qty", "quantity"):  # invoice qty x rate = total, same document
        sib = {g.name: g for g in allf if g.document_id == f.document_id}
        rate = next((sib[k] for k in ("rate", "unit_price", "price") if k in sib), None)
        tot = next((sib[k] for k in ("total", "invoice_total", "amount") if k in sib), None)
        q, rt, tt = (
            _dec(f.observed),
            _dec(rate.observed) if rate else None,
            _dec(tot.observed) if tot else None,
        )
        if None not in (q, rt, tt):
            ok = abs(q * rt - tt) <= Decimal("0.01")
            add(
                "invoice_math",
                V.MATCHED if ok else V.DISCREPANCY,
                "Quantity x rate equals the total."
                if ok
                else f"Quantity x rate is {q * rt}, but the total reads {tt}.",
                [f.evidence.evidence_id, rate.evidence.evidence_id, tot.evidence.evidence_id],
            )

    # 11. synthetic registry, only if a source was injected; never "externally verified"
    if registry is not None and pans:
        try:
            rec = registry.lookup(pans[0].normalized or pans[0].observed)
        except Exception:  # noqa: BLE001
            rec = None
            add(
                "registry_mock",
                V.NOT_VERIFIED,
                "SYNTHETIC mock registry was unavailable.",
                synthetic=True,
            )
        else:
            add(
                "registry_mock",
                V.MATCHED if rec else V.NOT_VERIFIED,
                "SYNTHETIC mock registry: "
                + (
                    "a test record exists for this PAN."
                    if rec
                    else "no test record for this PAN. This is not a government check."
                ),
                [pans[0].evidence.evidence_id],
                synthetic=True,
            )
    else:
        add(
            "external_verification",
            V.NOT_VERIFIED,
            "No authorised verification source is connected, so nothing is externally verified.",
        )
    return out


def overall(results: list[CheckResult]) -> str:
    s = {r.status for r in results}
    if V.DISCREPANCY in s:
        return "discrepancy_found"
    if V.UNREADABLE in s or V.NOT_VERIFIED in s:
        return "incomplete_or_unverified"
    return "information_matched"
