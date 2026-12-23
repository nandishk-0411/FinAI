"""Routes for the AI pipeline: owner progress, officer extraction view and corrections, manager health.

Owner payloads carry stages and plain wording only. Officer payloads show masked, evidence-linked
fields. Managers see queue health with no customer content. Every payload passes the output gate.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta

from fastapi import Depends, FastAPI, HTTPException
from pydantic import BaseModel, Field

from finai.agent1.redact import PAN
from finai.agent1.shield import ShieldError, mask
from finai.ai import PIPELINE_VERSION, explanations
from finai.ai import corrections as fixes
from finai.ai.jobs import JobQueue, requeue_application
from finai.ai.llm import transport_from_env
from finai.gates import GateError, business_pans_of, mask_identifiers, output_gate
from finai.ids import opaque_id
from finai.redaction import safe_field


class CorrectionIn(BaseModel):
    document_id: str
    evidence_id: str
    field_name: str | None = None  # needed only when one line holds two values
    corrected_value: str = Field(min_length=1, max_length=400)
    reason: str = Field(min_length=10, max_length=500)


def _loads(v):
    return json.loads(v) if v else None


def _masked(v: str) -> str:
    try:
        return mask(v, strict=False).text
    except ShieldError:
        return "[WITHHELD]"


def _field(f: dict, c: dict | None) -> dict:
    d = {
        "name": f["name"],
        "observed": safe_field(f["name"], _masked(f["observed"])),
        "normalized": f["normalized"] and safe_field(f["name"], _masked(f["normalized"])),
        "method": f["method"],
        "page": f["page"],
        "evidence_id": f["evidence"]["evidence_id"],
        "bbox": f["evidence"]["bbox"],
        "reading_uncertainty": f["reading_uncertainty"],
        "reason": f["reason"],
        "verification": f["verification"],
        "suspected_injection": f["suspected_injection"],
        "correction": c
        and {
            "value": safe_field(f["name"], _masked(c["corrected_value"])),
            "reviewer": c["reviewer_id"],
            "reason": c["reason"],
            "at": c["created_at"],
        },
    }
    # A business PAN may be shown to staff only under the `pan` key (the output gate's contract).
    pans = [
        x
        for x in (f["observed"], c and c["corrected_value"])
        if isinstance(x, str) and PAN.fullmatch(x)
    ]
    if f["name"] == "pan" and pans:
        d["pan"] = pans
    return d


def register_ai(app: FastAPI, *, who, role, svc, audit, queue: JobQueue, writer) -> None:
    def safe(payload):
        try:
            return mask_identifiers(output_gate(payload, business_pans_of(payload)))
        except GateError:
            raise HTTPException(500, "Response withheld by the output gate.") from None

    OWNER_WORDS = {
        "queued": "Waiting to be read",
        "reading": "Reading your file",
        "privacy_check": "Checking",
        "smart_checking": "Checking",
        "investigation": "Checking",
        "case_preparation": "Preparing for the bank team",
        "officer_review": "With the bank team",
    }

    @app.get("/api/applications/{app_id}/processing")
    def processing(app_id: str, u=Depends(who)):
        svc.get_for(u, app_id)  # 404 for anyone who may not see this case
        jobs = queue.for_application(app_id)
        docs = {d["id"]: d for d in svc.documents(app_id)}
        out = []
        for j in jobs:
            d = docs.get(j["document_id"])
            if d is None:
                continue
            out.append(
                {
                    "document_id": j["document_id"],
                    "file": d["original_filename"],
                    "step": OWNER_WORDS.get(j["stage"], "Checking"),
                    "state": j["status"],
                    "attempts": j["attempts"],
                    "max_attempts": j["max_attempts"],
                    "updated_at": j["updated_at"],
                    "completed_at": j["completed_at"],
                    "needs_replacement": d["stage"] in ("read_failed", "needs_attention"),
                    "message": d["stage_detail"]
                    if d["stage"] in ("read_failed", "needs_attention")
                    else None,
                    "retrying": j["status"] == "queued" and j["attempts"] > 0,
                }
            )
        return safe(
            {"application_id": app_id, "documents": out, "pipeline_version": PIPELINE_VERSION}
        )

    @app.get("/api/officer/applications/{app_id}/ai")
    def ai_view(app_id: str, u=Depends(who)):
        if u.role == "owner":
            raise HTTPException(403, "Officers and managers only.")
        svc.get_for(u, app_id)
        exts = svc.db.run(
            "SELECT * FROM document_extractions WHERE application_id=? AND superseded_at IS NULL ORDER BY created_at",
            (app_id,),
        )
        corr = {
            (c["document_id"], c["evidence_id"]): c
            for c in svc.db.run(
                "SELECT * FROM field_corrections WHERE application_id=? ORDER BY created_at",
                (app_id,),
            )
        }
        docs = []
        for e in exts:
            j = _loads(e["result_json"])
            docs.append(
                {
                    "document_id": e["document_id"],
                    "version": e["document_version"],
                    "type": e["doc_type"],
                    "status": e["status"],
                    "pages": j["read"]["pages"],
                    "reasons": j["read"]["reasons"],
                    "warnings": j["read"]["warnings"],
                    "fields": [
                        _field(f, corr.get((e["document_id"], f["evidence"]["evidence_id"])))
                        for f in j["fields"]
                    ],
                }
            )
        r = svc.db.run("SELECT * FROM ai_case_results WHERE application_id=?", (app_id,))
        res = r[0] if r else None
        return safe(
            {
                "application_id": app_id,
                "pipeline_version": PIPELINE_VERSION,
                "documents": docs,
                "checks": _loads(res["checks_json"]) if res else [],
                "investigator": _loads(res["outcome_json"]) if res else None,
                "briefing": _loads(res["briefing_json"]) if res else None,
                "mode": res["mode"] if res else "not_run",
                "status": res["status"] if res else "not_run",
                "jobs": queue.for_application(app_id),
                "human_review_required": True,
            }
        )

    @app.post("/api/officer/applications/{app_id}/ai/corrections")
    def correct(app_id: str, b: CorrectionIn, u=Depends(writer)):
        svc.get_for(u, app_id)
        if svc.row(app_id)["status"] == "decided":
            raise HTTPException(409, "This application has been decided.")
        row = svc.db.run(
            "SELECT result_json FROM document_extractions WHERE application_id=? AND document_id=? AND superseded_at IS NULL",
            (app_id, b.document_id),
        )
        if not row:
            raise HTTPException(404, "Unknown document.")
        field = next(
            (
                f
                for f in _loads(row[0]["result_json"])["fields"]
                if f["evidence"]["evidence_id"] == b.evidence_id
                and b.field_name in (None, f["name"])
            ),
            None,
        )
        if field is None:
            raise HTTPException(404, "Unknown evidence reference.")
        try:
            clean = mask(b.corrected_value, strict=False).text  # typed-in values are masked too
        except ShieldError:
            raise HTTPException(422, "That value could not be accepted.") from None
        applies = field["method"] == "ocr"
        note = (
            "The original reading is kept. The checks now use your correction."
            if applies
            else "Recorded. This value is the file's own text, not a misreading, so the checks still "
            "use it. If the document is wrong, ask the owner to replace it."
        )
        last = next(
            (
                c
                for c in reversed(fixes.load(svc.db, app_id))
                if (c["evidence_id"], c["field_name"]) == (b.evidence_id, field["name"])
            ),
            None,
        )
        if last and (last["corrected_value"], last["reviewer_id"]) == (clean, u.id):
            return {"ok": True, "duplicate": True, "applies_to_checks": applies, "note": note}
        svc.db.run(
            "INSERT INTO field_corrections(id,application_id,document_id,evidence_id,field_name,original_value,corrected_value,reviewer_id,reason,created_at) "
            "VALUES(?,?,?,?,?,?,?,?,?,?)",
            (
                opaque_id("cor"),
                app_id,
                b.document_id,
                b.evidence_id,
                field["name"],
                field["observed"],
                clean,
                u.id,
                b.reason,
                datetime.now(UTC).isoformat(),
            ),
        )
        fixes.refresh_checks(svc, app_id)
        explanations.prepare(svc, app_id, rules_only=True)  # the findings may have changed
        audit.append(
            u.id,
            u.role,
            "ai.field_corrected",
            app_id,
            {"document": b.document_id, "field": field["name"], "applies": applies},
        )
        return {"ok": True, "duplicate": False, "applies_to_checks": applies, "note": note}

    @app.post("/api/officer/applications/{app_id}/ai/rerun")
    def rerun(app_id: str, u=Depends(writer)):
        svc.get_for(u, app_id)
        n = requeue_application(queue, app_id)
        audit.append(u.id, u.role, "ai.rerun", app_id, {"jobs": n})
        return {"requeued": n}

    @app.get("/api/manager/pipeline")
    def pipeline_health(u=Depends(who)):
        if u.role != "manager":
            raise HTTPException(403, "Managers only.")
        cut = (datetime.now(UTC) - timedelta(seconds=90)).isoformat()
        workers = [
            {**dict(w), "alive": w["last_seen"] >= cut}
            for w in svc.db.run("SELECT * FROM worker_heartbeats ORDER BY last_seen DESC LIMIT 20")
        ]
        t = transport_from_env()
        failures = [
            dict(r)
            for r in svc.db.run(
                "SELECT id,application_id,stage,status,attempts,failure_code,failure_detail,updated_at FROM processing_jobs "
                "WHERE status IN ('needs_human','failed') ORDER BY updated_at DESC LIMIT 30"
            )
        ]
        c = svc.cfg
        if t is None:
            provider = {
                "configured": False,
                "mode": "rule_based",
                "note": "No model configured: rule-based checks only.",
            }
        else:
            provider = {
                "configured": True,
                "mode": t.mode,
                "provider": t.name,
                "model": t.model,
                "external": t.external,
                "external_allowed": c.ai_external,
                "available": (not t.external) or c.ai_external,
            }
        return {
            "queue": queue.stats(),
            "workers": workers,
            "failures": failures,
            "provider": provider,
            "ocr": {
                "engines_reported_by_workers": sorted(
                    {
                        w["ocr_engine"]
                        for w in workers
                        if w.get("ocr_engine") and w["ocr_engine"] != "none"
                    }
                ),
                "available": any(
                    w["alive"] and w.get("ocr_engine") not in (None, "none") for w in workers
                ),
            },
            "policy": {
                "pipeline_enabled": c.ai_pipeline,
                "real_kyc_allowed": c.real_kyc_allowed,
                "demo_mode": c.demo_mode,
            },
            "pipeline_version": PIPELINE_VERSION,
        }
