"""Code-enforced input and output gates shared by the API and the MCP server (ADR-0011/0012).

Output gate: fail closed. A string carrying an Aadhaar, phone, email or a PAN outside the allowed
business-PAN set is withheld; the log holds the category and JSON path, never the matched value.
"""

import logging
import math
import re
from collections.abc import Iterable
from typing import Any

from finai.agent1.redact import AADHAAR, EMAIL, GSTIN, PAN, PHONE
from finai.pii import mask_spans

log = logging.getLogger("finai.gates")
WITHHELD = "[WITHHELD: possible personal identifier]"
PACKET_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")
_NONNEG = {"actual", "expected", "lo", "hi", "band", "count", "counts"}
# A SHA-256 digest is 64 hex characters and can contain a ten-digit run that looks like a phone
# number. Only the whole value of a field named for a digest is exempt, and it must be exactly one
# lowercase hex digest, so no personal identifier can hide in it.
_DIGEST = re.compile(r"[0-9a-f]{64}")
_DIGEST_KEYS = {"sha256"}


class GateError(ValueError):
    """An input or output gate refused the data."""


def check_packet_id(v: object) -> str:
    if not isinstance(v, str) or not PACKET_ID.match(v):
        raise GateError("Invalid packet_id.")
    return v


def business_pans_of(*payloads: Any) -> frozenset[str]:
    """PANs that Agent 1 never masks: those in a `pan` field or embedded in a GSTIN."""
    found: set[str] = set()

    def walk(n: Any, key: str = "") -> None:
        if isinstance(n, dict):
            for k, v in n.items():
                if k == "pan" and isinstance(v, dict) and isinstance(v.get("value"), str):
                    walk(v["value"], "pan")  # Agent 1 field shape: {"pan": {"value": ...}}
                walk(v, k)
        elif isinstance(n, list):
            for v in n:
                walk(v, key)
        elif isinstance(n, str):
            found.update(GSTIN.findall(n))
            if key == "pan" and PAN.fullmatch(n):
                found.add(n)

    for p in payloads:
        walk(p)
    return frozenset(found)


def _leak(s: str, allowed: frozenset[str]) -> str | None:
    for name, rx in (("email", EMAIL), ("aadhaar", AADHAAR), ("phone", PHONE)):
        if rx.search(s):
            return name
    if any(m.group() not in allowed for m in PAN.finditer(s)):
        return "pan"
    return None


def pii_guard(payload: Any, allowed_pans: Iterable[str] = ()) -> Any:
    """Return payload with any leaking string replaced by WITHHELD."""
    allowed = frozenset(allowed_pans)

    def walk(n: Any, path: str, key: str = "") -> Any:
        if isinstance(n, dict):
            return {k: walk(v, f"{path}/{k}", k) for k, v in n.items()}
        if isinstance(n, list):
            return [walk(v, f"{path}/{i}", key) for i, v in enumerate(n)]
        if isinstance(n, str) and key in _DIGEST_KEYS and _DIGEST.fullmatch(n):
            return n
        if isinstance(n, str) and (cat := _leak(n, allowed)):
            log.error("outbound PII gate withheld a %s match at %s", cat, path)
            return WITHHELD
        return n

    return walk(payload, "")


def numbers_ok(payload: Any) -> Any:
    """Reject non-finite, absurd or negative-where-impossible numbers."""

    def walk(n: Any, key: str) -> None:
        if isinstance(n, dict):
            for k, v in n.items():
                walk(v, k)
        elif isinstance(n, list):
            for v in n:
                walk(v, key)
        elif isinstance(n, bool) or not isinstance(n, int | float):
            return
        elif (isinstance(n, float) and not math.isfinite(n)) or abs(n) > 1e12:
            raise GateError("Impossible number in output.")
        elif key in _NONNEG and n < 0:
            raise GateError("Impossible negative number in output.")

    walk(payload, "")
    return payload


def mask_identifiers(payload: Any) -> Any:
    """PAN and GSTIN in full never appear in a case response, business ones included."""
    if isinstance(payload, dict):
        return {k: mask_identifiers(v) for k, v in payload.items()}
    if isinstance(payload, list):
        return [mask_identifiers(v) for v in payload]
    if isinstance(payload, str) and not _DIGEST.fullmatch(payload):
        return mask_spans(payload, frozenset({"pan", "gstin"}))
    return payload


def output_gate(payload: Any, allowed_pans: Iterable[str] = ()) -> Any:
    return pii_guard(numbers_ok(payload), allowed_pans)
