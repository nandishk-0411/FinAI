"""Deterministic cross-document comparison. Agent 2 judges validity; this judges agreement."""

import re
from difflib import SequenceMatcher

from finai.agent1.schema import SanitizedPacket
from finai.agent2.ledger import Ledger
from finai.agent2.verify import _View, norm
from finai.agent3.models import ReconFinding

MINOR_SIMILARITY = 0.85
# rule -> (field, [document types compared])
COMPARES = (
    ("NAME_LEGAL", "legal_name", ("PAN", "GST_CERTIFICATE", "PARTNERSHIP_DEED")),
    ("NAME_TRADE", "trade_name", ("GST_CERTIFICATE", "UDYAM", "PARTNERSHIP_DEED", "UTILITY_BILL")),
    (
        "ADDRESS",
        "business_address",
        ("GST_CERTIFICATE", "UDYAM", "PARTNERSHIP_DEED", "UTILITY_BILL"),
    ),
)


def _key(s: str) -> str:
    return re.sub(r"[^\w ]", "", norm(s))  # case, spacing and punctuation only; "Rd" != "Road"


def reconcile(packet: SanitizedPacket, ledger: Ledger) -> list[ReconFinding]:
    v = _View(packet)
    nxt = max((int(f.id[2:]) for f in ledger.findings), default=0)
    out: list[ReconFinding] = []

    def add(rule, status, message, fields, **details):
        out.append(
            ReconFinding(
                id=f"F-{nxt + len(out) + 1:03d}",
                rule_id=rule,
                status=status,
                message=message,
                citations=[f.citation for f in fields if f is not None and f.citation],
                details={k: str(x) for k, x in details.items()},
            )
        )

    for rule, name, types in COMPARES:
        items = [(t, v.get(t, name)) for t in types]
        items = [(t, f) for t, f in items if f is not None and f.status == "FOUND"]
        if len(items) < 2:
            continue  # nothing to compare; absence is Agent 2's finding
        base = items[0][1].value
        worst_sim = min(SequenceMatcher(None, _key(base), _key(f.value)).ratio() for _, f in items)
        docs = ", ".join(t for t, _ in items)
        fields = [f for _, f in items]
        if all(_key(f.value) == _key(base) for _, f in items):
            add(rule, "PASS", f"{name} agrees across {docs}.", fields)
        elif worst_sim >= MINOR_SIMILARITY:
            add(
                rule,
                "SOFT_FLAG",
                f"{name} differs slightly across {docs}.",
                fields,
                kind="MINOR_DIFFERENCE",
                similarity=f"{worst_sim:.2f}",
            )  # noqa: E501
        else:
            add(
                rule,
                "SOFT_FLAG",
                f"{name} does not match across {docs}.",
                fields,
                kind="MISMATCH",
                similarity=f"{worst_sim:.2f}",
            )  # noqa: E501

    sig = v.get("PARTNERSHIP_DEED", "authorized_signatories")
    if sig is not None and sig.status == "FOUND":
        names = [norm(n) for n in sig.value]
        ok = bool(names) and len(set(names)) == len(names)
        add(
            "SIGNATORIES",
            "PASS" if ok else "SOFT_FLAG",
            f"{len(names)} authorised signatories named in the deed."
            if ok
            else "Authorised signatories are empty or repeated in the deed.",
            [sig],
            count=len(names),
        )  # noqa: E501
    return out
