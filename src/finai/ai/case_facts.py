"""Read-only assembly of one case's stored facts. Everything the case views, the copilot and the
KYC report show comes from here, so no view can drift from the database. No writes, no model."""

from __future__ import annotations

import json
from collections import defaultdict

from finai.agent1.reader import CANNOT_READ
from finai.agent1.redact import PAN
from finai.agent1.shield import ShieldError, mask
from finai.ai.case_status import (
    derive_stage,
    document_outcome,
    escalation,
    officer_display_name,
)
from finai.ai.checks import REQUIRED_DOCS
from finai.ai.docread import UNCLASSIFIED_REASON
from finai.redaction import safe_field


def loads(v):
    return json.loads(v) if v else None


def masked(text: str | None) -> str:
    try:
        return mask(text or "", strict=False).text
    except ShieldError:
        return "[WITHHELD]"


def load(svc, queue, app_id: str) -> dict:
    db = svc.db
    app = svc.row(app_id)
    docs = svc.documents(app_id)
    jobs = [dict(j) for j in (queue.for_application(app_id) if queue else [])]
    decisions = [
        dict(r) for r in db.run("SELECT * FROM decisions WHERE packet_id=? ORDER BY seq", (app_id,))
    ]
    exts: dict[str, dict] = {}
    for r in db.run(
        "SELECT * FROM document_extractions WHERE application_id=? AND superseded_at IS NULL "
        "ORDER BY created_at",
        (app_id,),
    ):
        j = loads(r["result_json"]) or {"read": {}, "fields": []}
        exts[r["document_id"]] = {
            "version": r["document_version"],
            "doc_type": r["doc_type"],
            "status": r["status"],
            "sha256": r["document_sha256"],
            "read": j.get("read", {}),
            "fields": j.get("fields", []),
        }
    ai_rows = db.run("SELECT * FROM ai_case_results WHERE application_id=?", (app_id,))
    ai = dict(ai_rows[0]) if ai_rows else None
    checks = loads(ai["checks_json"]) if ai and ai["checks_json"] else []
    outcome = loads(ai["outcome_json"]) if ai and ai["outcome_json"] else None
    briefing = loads(ai["briefing_json"]) if ai and ai["briefing_json"] else None
    replacements = [
        dict(r)
        for r in db.run(
            "SELECT * FROM document_replacements WHERE application_id=? ORDER BY replaced_at",
            (app_id,),
        )
    ]
    doc_requests = [
        dict(r)
        for r in db.run(
            "SELECT * FROM document_replacement_requests WHERE application_id=? ORDER BY created_at, id",
            (app_id,),
        )
    ]
    current = {d["id"] for d in docs}
    if ai and ai["status"] == "stale_replaced":
        # A file was replaced and the new copy is not checked yet. A finding that rests on the old
        # copy is not a finding about this case any more; the re-run brings back what still holds.
        checks = [
            c
            for c in checks
            if (ids := c.get("evidence_ids")) and all(e.split(":", 1)[0] in current for e in ids)
        ]
    asked = {r["document_id"]: r["reason"] for r in doc_requests if r["document_id"] in current}
    corrections = [
        dict(r)
        for r in db.run(
            "SELECT * FROM field_corrections WHERE application_id=? ORDER BY created_at", (app_id,)
        )
    ]
    officer = None
    if app.get("assigned_officer_id"):
        u = db.run(
            "SELECT id, full_name, staff_level, branch FROM users WHERE id=?",
            (app["assigned_officer_id"],),
        )
        officer = dict(u[0]) if u else None
    last = decisions[-1] if decisions else None
    stage = derive_stage(
        app_status=app["status"],
        decision=last["decision"] if last else None,
        decision_at=last["recorded_at"] if last else None,
        docs=docs,
        jobs=jobs,
        extraction_status={k: v["status"] for k, v in exts.items()},
        requested_docs=set(asked),
        escalated=escalation(db, app_id) is not None,
    )
    by_new = {r["new_document_id"]: r for r in replacements}
    entries = []
    for d in docs:
        ex = exts.get(d["id"])
        js = [j for j in jobs if j["document_id"] == d["id"]]
        latest = js[-1] if js else None
        disc = any(
            c["status"] == "discrepancy_found"
            and any(e.startswith(d["id"] + ":") for e in c.get("evidence_ids", []))
            for c in checks
        )
        out = document_outcome(
            stage=d["stage"],
            extraction_status=ex["status"] if ex else None,
            has_discrepancy=disc,
            job_status=latest["status"] if latest else None,
            failure_code=(latest or {}).get("failure_code"),
            requested_reason=asked.get(d["id"]),
            unclassified=bool(ex)
            and ex["read"].get("reasons") == [UNCLASSIFIED_REASON]
            and not any(f["observed"] == CANNOT_READ for f in ex["fields"]),
            earlier_check=svc.cfg.ai_pipeline and not ex and not latest,
            # no pipeline jobs means the legacy check, which compares everything in one pass
            cross_checked=not jobs or bool(checks and ai["status"] != "stale_replaced"),
        )
        chain, cur = [], d["id"]
        while cur in by_new and len(chain) < 20:
            chain.append(by_new[cur])
            cur = by_new[cur]["old_document_id"]
        entries.append(
            {
                "doc": d,
                "extraction": ex,
                "outcome": out,
                "has_discrepancy": disc,
                "version": len(chain) + 1,
                "previous": list(reversed(chain)),
                "job": latest,
            }
        )
    entity = (briefing or {}).get("business", {}).get("entity_type")
    required = list(REQUIRED_DOCS.get(entity or "", ()))
    types = {e["extraction"]["doc_type"] for e in entries if e["extraction"]}
    return {
        "app": app,
        "docs": docs,
        "entries": entries,
        "jobs": jobs,
        "decisions": decisions,
        "exts": exts,
        "ai": ai,
        "checks": checks,
        "outcome": outcome,
        "briefing": briefing,
        "replacements": replacements,
        "corrections": corrections,
        "doc_requests": doc_requests,
        "officer": officer,
        "officer_name": officer_display_name(officer["full_name"]) if officer else None,
        "stage": stage,
        "timeline": svc.timeline(app_id),
        "required": required,
        "missing_types": [t for t in required if t not in types],
        "entity_type": entity if entity and entity != "not provided" else app.get("entity_type"),
    }


# ---- evidence ----------------------------------------------------------------------------
def evidence_index(facts: dict) -> dict[str, dict]:
    """Every evidence id that exists in THIS case's current extractions -> where it points."""
    idx: dict[str, dict] = {}
    for doc_id, ex in facts["exts"].items():
        for ln in ex["read"].get("lines", []):
            eid = f"{doc_id}:v{ex['version']}:p{ln['page']}:l{ln['line']}"
            idx[eid] = {
                "evidence_id": eid,
                "document_id": doc_id,
                "doc_type": ex["doc_type"],
                "version": ex["version"],
                "page": ln["page"],
                "line": ln["line"],
                "text": masked(ln["text"]),
                "method": ln.get("method"),
                "bbox": ln.get("bbox"),
                "field": None,
            }
        for f in ex["fields"]:
            ev = f["evidence"]
            e = idx.setdefault(
                ev["evidence_id"],
                {
                    "evidence_id": ev["evidence_id"],
                    "document_id": doc_id,
                    "doc_type": ex["doc_type"],
                    "version": ex["version"],
                    "page": ev["page"],
                    "line": ev["line"],
                    "text": masked(f["observed"]),
                    "method": f["method"],
                    "bbox": ev.get("bbox"),
                    "field": None,
                },
            )
            e["field"] = f["name"]
    return idx


def evidence_refs(facts: dict) -> list[dict]:
    """Field-level evidence for the officer: masked value, page and uncertainty."""
    out = []
    for doc_id, ex in facts["exts"].items():
        for f in ex["fields"]:
            out.append(
                {
                    "evidence_id": f["evidence"]["evidence_id"],
                    "document_id": doc_id,
                    "doc_type": ex["doc_type"],
                    "version": ex["version"],
                    "field": f["name"],
                    **(
                        {"pan": f["observed"]}
                        if f["name"] == "pan" and PAN.fullmatch(f["observed"] or "")
                        else {}
                    ),
                    "value": safe_field(f["name"], masked(f["observed"])),
                    "page": f["page"],
                    "line": f["evidence"]["line"],
                    "bbox": f["evidence"].get("bbox"),
                    "method": f["method"],
                    "reading_uncertainty": f["reading_uncertainty"],
                    "verification": f["verification"],
                    "suspected_injection": f["suspected_injection"],
                }
            )
    return out


def reading_limits(facts: dict) -> list[dict]:
    """Per page reading confidence and method (text layer vs OCR) for each current document."""
    out = []
    for e in facts["entries"]:
        ex = e["extraction"]
        if not ex:
            continue
        out.append(
            {
                "document_id": e["doc"]["id"],
                "filename": e["doc"]["original_filename"],
                "status": ex["status"],
                "pages": [
                    {
                        "page": p["page"],
                        "method": p["method"],
                        "mean_confidence": p.get("mean_confidence"),
                        "quality": p.get("quality"),
                        "languages": p.get("languages", []),
                    }
                    for p in ex["read"].get("pages", [])
                ],
                "reasons": ex["read"].get("reasons", []),
                "warnings": ex["read"].get("warnings", []),
            }
        )
    return out


def messages_for(svc, app_id: str, audience: str | None = None) -> list[dict]:
    rows = svc.db.run(
        "SELECT * FROM chat_messages WHERE application_id=? ORDER BY created_at, id", (app_id,)
    )
    out = []
    for r in rows:
        r = dict(r)
        if audience and r["audience"] != audience:
            continue
        out.append(
            {
                "id": r["id"],
                "audience": r["audience"],
                "sender_role": r["sender_role"],
                "body": r["body"],
                "is_draft": bool(r["is_draft"]),
                "created_at": r["created_at"],
            }
        )
    return out


def group_checks(checks: list[dict]) -> dict[str, list[dict]]:
    g: dict[str, list[dict]] = defaultdict(list)
    for c in checks:
        g[c["status"]].append(c)
    return dict(g)
