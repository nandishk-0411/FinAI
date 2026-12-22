"""KYCBOT FastMCP server (ADR-0011): read-only tools plus one request-only human-gated stub.

    python -m finai.mcp_server            # stdio, seeded with the six synthetic packets

Nothing here can approve, reject or change a packet. `request_officer_decision` only records a
request that waits for a human in the officer UI. TODO(security-pass): the request log is in
memory, and the stdio transport has no authentication (ADR-0008).
"""

import contextvars
import functools
import inspect
import json
import re
import tempfile
import time
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal

from finai.agent1.redact import PAN
from finai.agent2.identifiers import gstin_check_char, gstin_checksum_ok, gstin_format_ok
from finai.agent2.registry import MockRegistry, RegistryDataSource
from finai.api.seed import seed_synthetic
from finai.api.store import MemoryPacketStore, PacketStore
from finai.gates import GateError, business_pans_of, check_packet_id, output_gate, pii_guard
from finai.ids import letters_only_id

if TYPE_CHECKING:
    from finai.applications import ApplicationService

# Trusted caller context, set by Python code (never by a model or a tool argument).
PRINCIPAL: contextvars.ContextVar = contextvars.ContextVar("kycbot_principal", default=None)
# the copilot's tool set for ONE case, bound by server code for the duration of one call
COPILOT_SESSION: contextvars.ContextVar = contextvars.ContextVar("kycbot_copilot", default=None)
_DOC_ID = re.compile(r"^[A-Za-z0-9_-]{4,64}$")

Decision = Literal["APPROVE", "REQUEST_RESCAN", "ESCALATE_HARD_FAIL"]
DECISIONS = ("APPROVE", "REQUEST_RESCAN", "ESCALATE_HARD_FAIL")
MIN_REASON, MAX_REASON = 10, 1000
_GSTIN = re.compile(r"^[0-9A-Z]{15}$")


class KycbotTools:
    def __init__(
        self,
        packets: PacketStore,
        registry: RegistryDataSource | None = None,
        apps: "ApplicationService | None" = None,
        traces: "TraceStore | None" = None,
    ):
        self.apps, self.traces = apps, traces
        self.packets = packets
        self.registry = registry or MockRegistry()
        self.requests: list[dict] = []

    def _rec(self, packet_id: str):
        rec = self.packets.get(check_packet_id(packet_id))
        if rec is None:
            raise GateError("Unknown packet.")
        return rec

    def _overall(self, ident: str) -> str:
        """Verdict for a packet or an application; the Smart Checker's result for the latter."""
        check_packet_id(ident)
        if self.packets.get(ident) is not None:
            return self.packets.get(ident).result.brief.overall  # type: ignore[union-attr]
        if self.apps is not None:
            try:
                app_id = self.apps.row(ident)["id"]
                run = self.apps.run_row(app_id)
            except Exception:
                raise GateError("Unknown packet.") from None
            if self._identity_mismatch(app_id):
                return "HARD_FAIL"
            return (
                ((run or {}).get("smart") or {}).get("overall", "MISSING_OR_UNVERIFIED")
                if run
                else "MISSING_OR_UNVERIFIED"
            )
        raise GateError("Unknown packet.")

    def _identity_mismatch(self, app_id: str) -> bool:
        """The AI pipeline found the business's GSTIN and PAN to disagree on the current files."""
        rows = self.apps.db.run(
            "SELECT checks_json, status FROM ai_case_results WHERE application_id=?", (app_id,)
        )
        if not rows or rows[0]["status"] == "stale_replaced" or not rows[0]["checks_json"]:
            return False
        return any(
            c["kind"] in ("gstin_pan_match", "gstin_checksum")
            and c["status"] == "discrepancy_found"
            for c in json.loads(rows[0]["checks_json"])
        )

    def _app(self, application_id: str) -> dict:
        check_packet_id(application_id)
        if self.apps is None:
            raise GateError("Applications are not available on this server.")
        try:
            return self.apps.row(application_id)
        except Exception:
            raise GateError("Unknown application.") from None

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

    # ---- application tools (live agents and the officer workbench) ----
    def get_application_context(self, application_id: str, audience: str = "officer") -> dict:
        """Masked facts for one application. Owner audience gets a plain checklist only."""
        from finai.agents.facts import build_facts

        app = self._app(application_id)
        if audience not in ("owner", "officer"):
            raise GateError("audience must be owner or officer.")
        if audience == "owner":
            v = self.apps.owner_view(application_id)  # type: ignore[union-attr]
            return {
                "application_id": application_id,
                "status": app["status"],
                "checklist": v["checklist"],
                "documents": [d["original_filename"] for d in v["documents"]],
            }
        ctx = self.apps.officer_context(application_id)  # type: ignore[union-attr]
        run = self.apps.run_row(application_id) or {}  # type: ignore[union-attr]
        facts = None
        if run.get("reader") and run.get("smart"):
            eff = self.apps.effective_reader(run["reader"], run["overrides"])  # type: ignore[union-attr]
            facts = build_facts(eff, run["smart"])
        return {
            "application_id": application_id,
            "status": app["status"],
            "business_name": app["business_name"],
            "smart": ctx["smart"],
            "facts": facts,
            "investigator": ctx["investigator"],
            "case_partner": ctx["case_partner"],
            "overrides": [
                {k: o[k] for k in ("field", "source_file", "line", "reason", "at")}
                for o in ctx["overrides"]
            ],
            "documents": [d["original_filename"] for d in ctx["documents"]],
            "masked": self.apps.masked_counts(application_id),  # type: ignore[union-attr]
        }

    def search_case_memory(self, application_id: str, query: str, k: int = 5) -> dict:
        """RAG over this business's masked visit memory only (the key comes from the application)."""
        app = self._app(application_id)
        if not isinstance(query, str) or not 1 <= len(query) <= 500:
            raise GateError("query must be 1 to 500 characters.")
        if not isinstance(k, int) or not 1 <= k <= 20:
            raise GateError("k must be 1 to 20.")
        return {"chunks": self.apps.memory.search(app["business_key"], query, k)}  # type: ignore[union-attr]

    def get_smart_check_results(self, application_id: str) -> dict:
        """The plain-Python Smart Checker's results for an application. Read-only."""
        self._app(application_id)
        run = self.apps.run_row(application_id) or {}  # type: ignore[union-attr]
        return run.get("smart") or {"overall": "MISSING_OR_UNVERIFIED", "checks": []}

    def get_investigator_report(self, application_id: str) -> dict:
        """The Investigator's typed flags and explanations. Read-only."""
        self._app(application_id)
        run = self.apps.run_row(application_id) or {}  # type: ignore[union-attr]
        return run.get("investigator") or {"flags": [], "issues": []}

    # ---- AI pipeline evidence tools (read-only, per-case, trusted caller) ----
    def _authorize(self, application_id: str) -> dict:
        """Gate 1 for case data: the caller identity comes from PRINCIPAL (server context). An owner
        never reaches staff tools; an officer needs assignment; a case that is not theirs is
        'unknown', not 'forbidden', so ids are never confirmed."""
        app = self._app(application_id)
        who = PRINCIPAL.get()
        if who is not None:
            if who.role == "owner" or not self.apps.can_see(who, app):  # type: ignore[union-attr]
                raise GateError("Unknown application.")
        return app

    def copilot_case_tool(self, application_id: str, tool: str, args: dict | None = None) -> dict:
        """The officer copilot's case tools. Only for the officer assigned to this case, inside a
        session the server opened: an outside MCP client has no session and no principal."""
        self._authorize(application_id)
        who, session = PRINCIPAL.get(), COPILOT_SESSION.get()
        if who is None or who.role != "officer" or session is None:
            raise GateError("Unknown application.")
        if session.app_id != application_id or session.officer.id != who.id:
            raise GateError("Unknown application.")
        if self.apps.row(application_id)["assigned_officer_id"] != who.id:  # type: ignore[union-attr]
            raise GateError("Unknown application.")
        return session.call(tool, args)

    def _ai_row(self, application_id: str) -> dict | None:
        rows = self.apps.db.run(
            "SELECT * FROM ai_case_results WHERE application_id=?", (application_id,)
        )  # type: ignore[union-attr]
        return dict(rows[0]) if rows else None

    def get_document_evidence(
        self, application_id: str, document_id: str = "", field: str = "", limit: int = 30
    ) -> dict:
        """Masked extracted fields with evidence ids, for ONE case. Read-only."""
        from finai.agent1.shield import ShieldError, mask

        self._authorize(application_id)
        if document_id and not _DOC_ID.match(document_id):
            raise GateError("document_id is not valid.")
        if not isinstance(limit, int) or not 1 <= limit <= 50:
            raise GateError("limit must be 1 to 50.")
        rows = self.apps.db.run(  # type: ignore[union-attr]
            "SELECT document_id, doc_type, result_json FROM document_extractions WHERE application_id=? "
            "AND superseded_at IS NULL",
            (application_id,),
        )
        out = []
        for r in rows:
            if document_id and r["document_id"] != document_id:
                continue  # a document of another case simply is not in this query
            for f in json.loads(r["result_json"])["fields"]:
                if field and f["name"] != field:
                    continue
                try:
                    shown = mask(f["observed"], strict=False).text
                except ShieldError:
                    shown = "[WITHHELD]"
                out.append(
                    {
                        "document_id": r["document_id"],
                        "type": r["doc_type"],
                        "field": f["name"],
                        "value": shown,
                        "evidence_id": f["evidence"]["evidence_id"],
                        "page": f["page"],
                        "reading_uncertainty": f["reading_uncertainty"],
                        "verification": f["verification"],
                    }
                )
        return {
            "application_id": application_id,
            "fields": out[:limit],
            "truncated": len(out) > limit,
        }

    def _stored_reads(self, application_id: str, document_id: str) -> list[dict]:
        """Stored ReadDocument blobs of ONE case (never reads files or other cases)."""
        if document_id and not _DOC_ID.match(document_id):
            raise GateError("document_id is not valid.")
        rows = self.apps.db.run(  # type: ignore[union-attr]
            "SELECT document_id, doc_type, result_json FROM document_extractions WHERE application_id=? "
            "AND superseded_at IS NULL",
            (application_id,),
        )
        return [
            {
                "document_id": r["document_id"],
                "doc_type": r["doc_type"],
                **json.loads(r["result_json"])["read"],
            }
            for r in rows
            if not document_id or r["document_id"] == document_id
        ]

    def get_document_tables(self, application_id: str, document_id: str = "") -> dict:
        """Structured tables Docling extracted (cells already masked at storage time). Read-only."""
        self._authorize(application_id)
        out = []
        for r in self._stored_reads(application_id, document_id):
            for t in r.get("tables", [])[:10]:
                out.append(
                    {
                        "document_id": r["document_id"],
                        "type": r["doc_type"],
                        "table_id": t["table_id"],
                        "page": t["page"],
                        "header_rows": t["header_rows"],
                        "grid": t["grid"][:60],
                        "bbox": t.get("bbox"),
                    }
                )
        return {"application_id": application_id, "tables": out[:20], "parser": "docling"}

    def get_document_quality(self, application_id: str, document_id: str = "") -> dict:
        """Parser, engine, per-page method/confidence and the recommended action. Read-only."""
        self._authorize(application_id)
        out = []
        for r in self._stored_reads(application_id, document_id):
            pages = r.get("pages", [])
            bad = [p["page"] for p in pages if p.get("quality") != "ok"]
            out.append(
                {
                    "document_id": r["document_id"],
                    "type": r["doc_type"],
                    "status": r["status"],
                    "parser": r.get("parser", "legacy"),
                    "engine": r.get("engine"),
                    "quality_score": r.get("quality_score"),
                    "reading_uncertainty": r.get("reading_uncertainty"),
                    "pages": [
                        {
                            "page": p["page"],
                            "method": p["method"],
                            "confidence": p.get("mean_confidence"),
                            "quality": p.get("quality"),
                        }
                        for p in pages
                    ],
                    "recommended_action": "accept"
                    if r["status"] == "ok"
                    else ("request_replacement" if r["status"] == "unreadable" else "human_review"),
                    "pages_needing_attention": bad,
                }
            )
        return {"application_id": application_id, "documents": out}

    def get_verification_status(self, application_id: str) -> dict:
        """Check results grouped by the shared status vocabulary. Read-only."""
        self._authorize(application_id)
        row = self._ai_row(application_id)
        checks = json.loads(row["checks_json"]) if row and row["checks_json"] else []
        counts: dict[str, int] = {}
        for c in checks:
            counts[c["status"]] = counts.get(c["status"], 0) + 1
        return {
            "application_id": application_id,
            "counts": counts,
            "checks": checks,
            "externally_verified": False,
            "note": "Nothing is externally verified in this build.",
        }

    def list_missing_documents(self, application_id: str) -> dict:
        """Required document types not yet received, from the stored briefing. Read-only."""
        self._authorize(application_id)
        row = self._ai_row(application_id)
        b = json.loads(row["briefing_json"]) if row and row["briefing_json"] else {}
        return {
            "application_id": application_id,
            "missing": (b.get("completeness") or {}).get("missing", []),
            "entity_type": (b.get("business") or {}).get("entity_type", "not provided"),
        }

    def get_investigator_findings(self, application_id: str) -> dict:
        """The evidence-grounded investigator outcome, including an honest failure status. Read-only."""
        self._authorize(application_id)
        row = self._ai_row(application_id)
        if not row:
            return {"application_id": application_id, "status": "not_run", "report": None}
        o = json.loads(row["outcome_json"])
        return {
            "application_id": application_id,
            "status": o["status"],
            "mode": o["mode"],
            "provider": o.get("provider", ""),
            "report": (
                json.loads(row["briefing_json"]).get("investigator")
                if row["briefing_json"]
                else None
            ),
            "needs_manual_review": o["needs_manual_review"],
            "human_review_required": True,
        }

    # ---- human-gated, request only ----
    def request_officer_decision(self, packet_id: str, decision: Decision, reason: str) -> dict:
        """Ask a human officer to decide. Records a PENDING request; never approves anything."""
        overall = self._overall(packet_id)
        if decision not in DECISIONS:
            raise GateError(f"decision must be one of {', '.join(DECISIONS)}.")
        reason = reason.strip() if isinstance(reason, str) else ""
        if not MIN_REASON <= len(reason) <= MAX_REASON:
            raise GateError(f"reason must be {MIN_REASON} to {MAX_REASON} characters.")
        if decision == "APPROVE" and overall == "HARD_FAIL":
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
    "get_application_context",
    "search_case_memory",
    "get_smart_check_results",
    "get_investigator_report",
    "get_document_evidence",
    "get_verification_status",
    "list_missing_documents",
    "get_investigator_findings",
    "get_document_tables",
    "get_document_quality",
)


class TraceStore:
    """Every live tool slip, allowed or blocked, lands in `mcp_traces`."""

    def __init__(self, db):
        self.db = db

    def record(self, **t) -> None:
        self.db.run(
            "INSERT INTO mcp_traces(id,application_id,caller,tool_name,inputs_json,gate_1_result,"
            "gate_2_result,status,output_preview,duration_ms,created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
            (
                letters_only_id(),
                t["application_id"],
                t["caller"],
                t["tool"],
                t["inputs"],
                t["g1"],
                t["g2"],
                t["status"],
                t["preview"],
                t["ms"],
                datetime.now(UTC).isoformat(),
            ),
        )

    def list(
        self,
        application_id: str | None = None,
        limit: int = 100,
        *,
        allowed_application_ids: list[str] | None = None,
    ) -> list[dict]:
        sql, args = "SELECT * FROM mcp_traces", ()
        if application_id:
            sql, args = sql + " WHERE application_id=?", (application_id,)
        elif allowed_application_ids is not None:
            if not allowed_application_ids:
                return []
            placeholders = ",".join("?" for _ in allowed_application_ids)
            sql += f" WHERE application_id IN ({placeholders})"
            args = tuple(allowed_application_ids)
        rows = self.db.run(
            sql + " ORDER BY created_at DESC LIMIT ?", (*args, max(1, min(limit, 500)))
        )
        return [{**dict(r), "inputs": json.loads(r["inputs_json"] or "{}")} for r in rows]


def gate1(tools: "KycbotTools", tool: str, args: dict) -> None:
    """Input Gate: valid ids and enums, a 10 to 1000 character reason, no APPROVE on a HARD_FAIL."""
    for k, v in args.items():
        if k in ("packet_id", "application_id"):
            check_packet_id(v)
        elif k == "audience" and v not in ("owner", "officer"):
            raise GateError("audience must be owner or officer.")
    if tool == "request_officer_decision":
        if args.get("decision") not in DECISIONS:
            raise GateError(f"decision must be one of {', '.join(DECISIONS)}.")
        reason = args.get("reason")
        reason = reason.strip() if isinstance(reason, str) else ""
        if not MIN_REASON <= len(reason) <= MAX_REASON:
            raise GateError(f"reason must be {MIN_REASON} to {MAX_REASON} characters.")
        if args["decision"] == "APPROVE" and tools._overall(args["packet_id"]) == "HARD_FAIL":
            raise GateError(
                "A HARD_FAIL cannot be approved (failed checks, or GSTIN and PAN disagree); "
                "request a rescan or escalate."
            )


def _traced(tools: "KycbotTools", name: str, fn):
    sig = inspect.signature(fn)

    @functools.wraps(fn)
    def wrapper(*a, caller: str = "mcp-client", **kw):
        args = dict(sig.bind(*a, **kw).arguments)
        t0, g1, g2, status = time.perf_counter(), "PASS", "N/A", "OK"
        out: Any = None
        try:
            gate1(tools, name, args)
            result = fn(*a, **kw)
            out = output_gate(result, business_pans_of(result))
            g2 = "WITHHELD_PARTS" if "WITHHELD" in json.dumps(out, default=str) else "PASS"
            return out
        except GateError as e:
            g1, status = (f"BLOCKED: {e}", "BLOCKED_GATE1") if g1 == "PASS" else (g1, "ERROR")
            raise
        finally:
            if tools.traces is not None:
                preview = json.dumps(out, default=str)[:300] if out is not None else ""
                inputs = json.dumps(pii_guard(args), default=str)
                if len(inputs) > 2000:
                    inputs = json.dumps({"truncated": True})
                tools.traces.record(
                    application_id=args.get("application_id") or args.get("packet_id"),
                    caller=str(caller)[:60],
                    tool=name,
                    inputs=inputs,
                    g1=g1,
                    g2=g2,
                    status=status,
                    preview=preview,
                    ms=int((time.perf_counter() - t0) * 1000),
                )

    params = [
        *sig.parameters.values(),
        inspect.Parameter(
            "caller", inspect.Parameter.KEYWORD_ONLY, default="mcp-client", annotation=str
        ),
    ]
    wrapper.__signature__ = sig.replace(parameters=params)  # type: ignore[attr-defined]
    wrapper.__annotations__ = {**getattr(fn, "__annotations__", {}), "caller": str}
    return wrapper


def build_server(tools: KycbotTools | None = None) -> Any:
    from fastmcp import FastMCP  # lazy: the extra is optional

    if tools is None:
        store = MemoryPacketStore()
        seed_synthetic(store, Path(tempfile.mkdtemp(prefix="finai-mcp-")))
        tools = KycbotTools(store)
    mcp = FastMCP("kycbot")
    for name in READ_ONLY:
        mcp.tool(
            _traced(tools, name, getattr(tools, name)),
            name=name,
            annotations={"readOnlyHint": True, "destructiveHint": False},
        )
    mcp.tool(
        _traced(tools, "copilot_case_tool", tools.copilot_case_tool),
        name="copilot_case_tool",
        annotations={"readOnlyHint": False, "destructiveHint": False},  # may save an unsent draft
    )
    mcp.tool(
        _traced(tools, "request_officer_decision", tools.request_officer_decision),
        name="request_officer_decision",
        annotations={"readOnlyHint": False, "destructiveHint": False},
    )
    return mcp


if __name__ == "__main__":
    build_server().run()
