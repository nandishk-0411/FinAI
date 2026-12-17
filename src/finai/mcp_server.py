"""KYCBOT FastMCP server (ADR-0011): read-only tools plus one request-only human-gated stub.

    python -m finai.mcp_server            # stdio, seeded with the six synthetic packets

Nothing here can approve, reject or change a packet. `request_officer_decision` only records a
request that waits for a human in the officer UI. TODO(security-pass): the request log is in
memory, and the stdio transport has no authentication (ADR-0008).
"""

import re
import tempfile
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from finai.agent1.redact import PAN
from finai.agent2.identifiers import gstin_check_char, gstin_checksum_ok, gstin_format_ok
from finai.agent2.registry import MockRegistry, RegistryDataSource
from finai.api.seed import seed_synthetic
from finai.api.store import MemoryPacketStore, PacketStore
from finai.forecast import TurnoverForecaster, forecast_packet, get_forecaster
from finai.gates import GateError, business_pans_of, check_packet_id, output_gate

Decision = Literal["APPROVE", "REQUEST_RESCAN", "ESCALATE_HARD_FAIL"]
DECISIONS = ("APPROVE", "REQUEST_RESCAN", "ESCALATE_HARD_FAIL")
MIN_REASON, MAX_REASON = 10, 1000
_GSTIN = re.compile(r"^[0-9A-Z]{15}$")


class KycbotTools:
    def __init__(
        self,
        packets: PacketStore,
        registry: RegistryDataSource | None = None,
        forecaster: TurnoverForecaster | None = None,
    ):
        self.packets = packets
        self.registry = registry or MockRegistry()
        self.forecaster = forecaster or get_forecaster()
        self.requests: list[dict] = []

    def _rec(self, packet_id: str):
        rec = self.packets.get(check_packet_id(packet_id))
        if rec is None:
            raise GateError("Unknown packet.")
        return rec

    # ---- read-only ----
    def list_packets(self) -> list[dict]:
        """List packets with their verdicts. Read-only."""
        rows = [
            {
                "packet_id": r.packet_id,
                "name": r.name or r.packet_id,
                "overall": r.result.brief.overall,
                "packet_status": r.result.packet.status,
            }
            for r in self.packets.all()
        ]
        return output_gate(rows)

    def get_packet_summary(self, packet_id: str) -> dict:
        """Counts and ids for one packet: no document text, no personal identifiers. Read-only."""
        rec = self._rec(packet_id)
        findings = rec.result.ledger.findings
        out = {
            "packet_id": rec.packet_id,
            "name": rec.name or rec.packet_id,
            "overall": rec.result.brief.overall,
            "packet_status": rec.result.packet.status,
            "documents": [d.type for d in rec.result.packet.documents],
            "finding_counts": {
                s: sum(f.status == s for f in findings)
                for s in sorted({f.status for f in findings})
            },
            "hard_fail_ids": rec.result.brief.hard_fail_ids,
            "pii_masked_counts": rec.result.packet.redaction_log.counts.model_dump(),
        }
        return output_gate(out)

    def verify_gstin_checksum(self, gstin: str) -> dict:
        """Check a GSTIN's format and mod-36 check digit. Read-only, pure function."""
        if not isinstance(gstin, str) or not _GSTIN.match(gstin):
            raise GateError("gstin must be 15 upper-case letters or digits.")
        ok = gstin_format_ok(gstin)
        return output_gate(
            {
                "format_ok": ok,
                "checksum_ok": ok and gstin_checksum_ok(gstin),
                "expected_check_char": gstin_check_char(gstin[:14]),
            }
        )

    def lookup_mock_registry(self, pan: str) -> dict:
        """Look a PAN up in the synthetic mock registry. Read-only; not a government system."""
        if not isinstance(pan, str) or not PAN.fullmatch(pan):
            raise GateError("pan must match the 10-character PAN format.")
        rec = self.registry.lookup(pan)
        return output_gate({"found": rec is not None, "record": rec, "synthetic": True}, [pan])

    def get_forecast_summary(self, packet_id: str) -> dict:
        """Turnover forecast band and flagged months for a packet. Read-only, advisory."""
        self._rec(packet_id)
        fc = forecast_packet(packet_id, self.forecaster)
        if fc is None:
            raise GateError("No monthly sales series for this packet.")
        keep = ("packet_id", "method", "method_label", "band", "unit", "flagged_months", "note")
        return output_gate(
            {k: fc[k] for k in keep}
            | {"review_points": [p for p in fc["points"] if p["phase"] == "review"]}
        )

    # ---- human-gated, request only ----
    def request_officer_decision(self, packet_id: str, decision: Decision, reason: str) -> dict:
        """Ask a human officer to decide. Records a PENDING request; never approves anything."""
        rec = self._rec(packet_id)
        if decision not in DECISIONS:
            raise GateError(f"decision must be one of {', '.join(DECISIONS)}.")
        reason = reason.strip() if isinstance(reason, str) else ""
        if not MIN_REASON <= len(reason) <= MAX_REASON:
            raise GateError(f"reason must be {MIN_REASON} to {MAX_REASON} characters.")
        if decision == "APPROVE" and rec.result.brief.overall == "HARD_FAIL":
            raise GateError("A HARD_FAIL cannot be approved; request a rescan or escalate.")
        req = {
            "request_id": f"REQ-{uuid.uuid4().hex[:8]}",
            "packet_id": packet_id,
            "requested_decision": decision,
            "reason": reason,
            "status": "PENDING_HUMAN_REVIEW",
            "requested_at": datetime.now(UTC).isoformat(),
            "note": "Recorded as a request only. A human officer must decide in the KYCBOT UI.",
        }
        safe = output_gate(
            req, business_pans_of(req)
        )  # withhold a reason that carries personal data
        self.requests.append(safe)
        return safe


READ_ONLY = (
    "list_packets",
    "get_packet_summary",
    "verify_gstin_checksum",
    "lookup_mock_registry",
    "get_forecast_summary",
)


def build_server(tools: KycbotTools | None = None) -> Any:
    from fastmcp import FastMCP  # lazy: the extra is optional

    if tools is None:
        store = MemoryPacketStore()
        seed_synthetic(store, Path(tempfile.mkdtemp(prefix="finai-mcp-")))
        tools = KycbotTools(store)
    mcp = FastMCP("kycbot")
    for name in READ_ONLY:
        mcp.tool(getattr(tools, name), annotations={"readOnlyHint": True, "destructiveHint": False})
    mcp.tool(
        tools.request_officer_decision,
        annotations={"readOnlyHint": False, "destructiveHint": False},
    )
    return mcp


if __name__ == "__main__":
    build_server().run()
