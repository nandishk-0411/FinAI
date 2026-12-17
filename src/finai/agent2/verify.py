"""Agent 2: deterministic rules over a sanitized packet. No LLM, no clock, no network."""

from datetime import date

from finai.agent1.llm import EXPECTED_FIELDS
from finai.agent1.schema import ExtractedField, SanitizedPacket
from finai.agent2 import identifiers as ids
from finai.agent2.ledger import Finding, Ledger, Status, worst
from finai.agent2.registry import RegistryDataSource

REQUIRED_DOCS = tuple(t for t in EXPECTED_FIELDS if t != "UNKNOWN")
# ADR-0006: synthetic fixtures break the "4th letter = holder type" rule, so a mismatch is soft.
ENTITY_TYPE_MISMATCH: Status = "SOFT_FLAG"
# registry status -> finding status; anything unlisted is a soft flag
REGISTRY_STATUS: dict[str, Status] = {
    "Active": "PASS",
    "Cancelled": "HARD_FAIL",
    "Expired": "HARD_FAIL",
    "Suspended": "SOFT_FLAG",
}


def norm(s: str) -> str:
    return " ".join(s.split()).casefold()


class _Builder:
    def __init__(self):
        self.findings: list[Finding] = []

    def add(self, rule_id, status, message, fields=(), **details):
        cites = []
        for f in fields:
            if f is not None and f.citation is not None and f.citation not in cites:
                cites.append(f.citation)
        self.findings.append(
            Finding(
                id=f"F-{len(self.findings) + 1:03d}",
                rule_id=rule_id,
                status=status,
                message=message,
                citations=cites,
                details={k: str(v) for k, v in details.items()},
            )
        )


class _View:
    """First FOUND value per (document type, field); the first non-FOUND field as a fallback."""

    def __init__(self, packet: SanitizedPacket):
        self.docs = [d for d in packet.documents if d.status == "OK"]
        self.types = {d.type for d in self.docs}

    def get(self, doc_type: str, name: str) -> ExtractedField | None:
        cands = [d.fields[name] for d in self.docs if d.type == doc_type and name in d.fields]
        return next((f for f in cands if f.status == "FOUND"), cands[0] if cands else None)

    def value(self, doc_type: str, name: str) -> str | None:
        f = self.get(doc_type, name)
        return f.value if f is not None and f.status == "FOUND" else None


def _required(b: _Builder, v: _View):
    for t in REQUIRED_DOCS:
        if t not in v.types:
            b.add(
                "REQUIRED_DOC", "MISSING_OR_UNVERIFIED", f"Required document missing: {t}.", doc=t
            )
            continue
        b.add("REQUIRED_DOC", "PASS", f"{t} present.", doc=t)
        for name in EXPECTED_FIELDS[t]:
            f = v.get(t, name)
            if f is None or f.status != "FOUND":
                st = f.status if f else "NOT_PRESENT"
                b.add(
                    "REQUIRED_FIELD",
                    "MISSING_OR_UNVERIFIED",
                    f"{t}.{name} is not usable ({st}).",
                    [f],
                    doc=t,
                    field=name,
                    field_status=st,
                )  # noqa: E501


def _identifiers(b: _Builder, v: _View, eval_date: date) -> str | None:
    """Returns the business PAN when it is usable for the registry lookup."""
    pan_f = v.get("PAN", "pan")
    pan = v.value("PAN", "pan")
    if pan is not None:
        ok = bool(ids.PAN_RX.match(pan))
        b.add(
            "PAN_FORMAT",
            "PASS" if ok else "HARD_FAIL",
            "PAN format valid." if ok else "PAN is not 10 characters in the AAAAA9999A form.",
            [pan_f],
            pan=pan,
        )  # noqa: E501
        if ok and "PARTNERSHIP_DEED" in v.types:
            fine = pan[3] == ids.ENTITY_CHAR_FIRM
            b.add(
                "PAN_ENTITY_TYPE",
                "PASS" if fine else ENTITY_TYPE_MISMATCH,
                "PAN 4th letter matches a partnership firm."
                if fine
                else "PAN 4th letter does not match a partnership firm (see ADR-0006).",
                [pan_f],
                fourth_letter=pan[3],
            )  # noqa: E501
        if not ok:
            pan = None
    udy_pan_f, udy_pan = v.get("UDYAM", "pan"), v.value("UDYAM", "pan")
    if udy_pan is not None and pan is not None:
        same = udy_pan == pan
        b.add(
            "PAN_CROSS_DOC",
            "PASS" if same else "SOFT_FLAG",
            "PAN agrees between PAN extract and Udyam."
            if same
            else "PAN differs between PAN extract and Udyam.",
            [pan_f, udy_pan_f],
        )

    g_f, g = v.get("GST_CERTIFICATE", "gstin"), v.value("GST_CERTIFICATE", "gstin")
    if g is not None:
        fmt = ids.gstin_format_ok(g)
        b.add(
            "GSTIN_FORMAT",
            "PASS" if fmt else "HARD_FAIL",
            "GSTIN format valid." if fmt else "GSTIN is not a valid 15-character GSTIN.",
            [g_f],
            gstin=g,
        )
        if fmt:
            ck = ids.gstin_checksum_ok(g)
            b.add(
                "GSTIN_CHECKSUM",
                "PASS" if ck else "HARD_FAIL",
                "GSTIN check digit valid." if ck else "GSTIN check digit is wrong.",
                [g_f],
                gstin=g,
            )
            if pan is not None:
                emb = g[2:12] == pan
                b.add(
                    "GSTIN_PAN_MATCH",
                    "PASS" if emb else "HARD_FAIL",
                    "PAN inside the GSTIN matches the business PAN."
                    if emb
                    else "PAN inside the GSTIN differs from the business PAN.",
                    [g_f, pan_f],
                    gstin=g,
                    pan=pan,
                )  # noqa: E501

    u_f, u = v.get("UDYAM", "udyam_number"), v.value("UDYAM", "udyam_number")
    if u is not None:
        ok = bool(ids.UDYAM_RX.match(u))
        b.add(
            "UDYAM_FORMAT",
            "PASS" if ok else "SOFT_FLAG",
            "Udyam number format valid (Udyam does not expire, so no expiry check applies)."
            if ok
            else "Udyam number is not in the UDYAM-XX-00-0000000 form.",
            [u_f],
            udyam=u,
        )  # noqa: E501

    e_f, e = v.get("SHOP_ACT_LICENCE", "expiry_date"), v.value("SHOP_ACT_LICENCE", "expiry_date")
    if e is not None:
        try:
            valid = date.fromisoformat(e) >= eval_date
        except ValueError:
            b.add(
                "LICENCE_EXPIRY", "MISSING_OR_UNVERIFIED", "Expiry date is not a valid date.", [e_f]
            )  # noqa: E501
        else:
            b.add(
                "LICENCE_EXPIRY",
                "PASS" if valid else "HARD_FAIL",
                "Licence is in date." if valid else "Licence expired before the evaluation date.",
                [e_f],
                expiry=e,
                evaluation_date=eval_date.isoformat(),
            )  # noqa: E501
    return pan


def _registry(b: _Builder, v: _View, pan: str | None, reg: RegistryDataSource):
    if pan is None:
        b.add("REGISTRY_LOOKUP", "MISSING_OR_UNVERIFIED", "No usable business PAN to look up.")
        return
    try:
        rec = reg.lookup(pan)
    except Exception as e:  # timeout or any lookup error: unverified, never a pass
        b.add(
            "REGISTRY_LOOKUP",
            "UNVERIFIED_TIMEOUT",
            "Registry lookup timed out or failed.",
            pan=pan,
            error=type(e).__name__,
        )  # noqa: E501
        return
    if rec is None:
        b.add(
            "REGISTRY_LOOKUP", "MISSING_OR_UNVERIFIED", "No registry record for this PAN.", pan=pan
        )  # noqa: E501
        return
    b.add("REGISTRY_LOOKUP", "PASS", "Registry record found.", pan=pan)
    for key, label in (
        ("entity_status", "Entity"),
        ("gst_status", "GST"),
        ("udyam_status", "Udyam"),
        ("shop_act_status", "Shop Act licence"),
    ):
        st = rec.get(key)
        b.add(
            "REGISTRY_STATUS",
            REGISTRY_STATUS.get(st, "SOFT_FLAG"),
            f"{label} registry status is {st}.",
            item=key,
            registry_status=st,
        )  # noqa: E501
    for rule, doc, name, key in (
        ("REGISTRY_LEGAL_NAME", "PAN", "legal_name", "legal_name"),
        ("REGISTRY_TRADE_NAME", "GST_CERTIFICATE", "trade_name", "trade_name"),
        ("REGISTRY_TRADE_NAME", "UDYAM", "trade_name", "trade_name"),
        ("REGISTRY_GSTIN", "GST_CERTIFICATE", "gstin", "gstin"),
        ("REGISTRY_UDYAM", "UDYAM", "udyam_number", "udyam_number"),
    ):
        val = v.value(doc, name)
        if val is None:
            continue
        same = norm(val) == norm(rec.get(key) or "")
        b.add(
            rule,
            "PASS" if same else "SOFT_FLAG",
            f"{doc}.{name} matches the registry."
            if same
            else f"{doc}.{name} differs from the registry.",  # noqa: E501
            [v.get(doc, name)],
            document=doc,
        )


def verify(packet: SanitizedPacket, eval_date: date, registry: RegistryDataSource) -> Ledger:
    b, v = _Builder(), _View(packet)
    if packet.status != "COMPLETE":  # ADR-0004: NEEDS_ATTENTION is "not clean", never "no mismatch"
        b.add(
            "PACKET_STATUS",
            "MISSING_OR_UNVERIFIED",
            "Agent 1 marked the packet NEEDS_ATTENTION: parts could not be read or protected.",
        )
    _required(b, v)
    pan = _identifiers(b, v, eval_date)
    _registry(b, v, pan, registry)
    return Ledger(
        packet_id=packet.packet_id,
        evaluation_date=eval_date.isoformat(),
        packet_status=packet.status,
        overall=worst(f.status for f in b.findings),
        findings=b.findings,
    )
