"""Agentic backend routes: manager operations metrics and controls, owner/officer case status,
document replacement, notifications and role migration. See docs/api-agentic-backend.md.

Everything returned is derived from stored records: there are no hardcoded numbers. Manager
payloads carry application ids and stages only (no business names, no document text). Owner
payloads use plain words and the assigned officer's professional display name, nothing else.
"""

from __future__ import annotations

import json
import os
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Annotated, Literal

from fastapi import Depends, FastAPI, File, HTTPException, UploadFile
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from finai.ai import PIPELINE_VERSION, roles
from finai.ai.assignment import AssignmentService
from finai.ai.case_status import ESCALATE, escalation
from finai.ai.replacement import versions
from finai.ai.supervisor import Supervisor
from finai.gates import GateError, business_pans_of, output_gate

DOC_STATUS = {
    "received": "Received",
    "queued": "Queued",
    "reading": "Reading",
    "checking": "Checking",
    "investigation": "Investigation",
    "additional_documents_required": "Additional Documents Required",
    "officer_review": "Officer Review",
    "completed": "Completed",
}
PROGRESS = ["received", "queued", "reading", "checking", "investigation", "officer_review"]
AUDIT_PREFIXES = (
    "assignment.", "supervisor.", "role.", "officer.availability", "ai.", "document.replace",
    "decision.", "recommendation.",
)  # fmt: skip


class AvailabilityIn(BaseModel):
    availability: Literal["available", "busy", "away"]
    max_open_cases: int | None = Field(default=None, ge=1, le=200)


class SelfAvailabilityIn(BaseModel):
    availability: Literal["available", "busy", "away"]


class ReassignIn(BaseModel):
    officer_id: str
    reason: str = Field(min_length=10, max_length=500)


class RecommendationOverrideIn(BaseModel):
    agent: Literal["supervisor", "investigator", "case_partner"]
    value: str = Field(min_length=1, max_length=500)
    reason: str = Field(min_length=10, max_length=500)


class MigrationDecisionIn(BaseModel):
    approve: bool
    reason: str = Field(min_length=10, max_length=500)


def _now() -> datetime:
    return datetime.now(UTC)


def pct(values: list[float], q: float) -> float | None:
    """Nearest-rank percentile; None when there is no data."""
    if not values:
        return None
    v = sorted(values)
    k = max(0, min(len(v) - 1, int(-(-q * len(v) // 1)) - 1))
    return round(v[k], 3)


def _secs(a: str | None, b: str | None) -> float | None:
    if not a or not b:
        return None
    try:
        return (datetime.fromisoformat(b) - datetime.fromisoformat(a)).total_seconds()
    except ValueError:
        return None


# ---- metric builders (pure functions of stored records; unit-tested with seeded data) ---------
def job_metrics(svc) -> dict:
    db = svc.db
    q = svc.ai_queue.stats() if svc.ai_queue else {}
    by_stage = {
        r["stage"]: int(r["n"])
        for r in db.run(
            "SELECT stage, COUNT(*) AS n FROM processing_jobs WHERE status IN ('queued','running') GROUP BY stage"
        )
    }
    done = db.run(
        "SELECT j.created_at, j.completed_at, (SELECT MAX(e.created_at) FROM case_events e "
        "WHERE e.document_id=j.document_id AND e.stage='reading' AND e.created_at<=j.completed_at) AS began "
        "FROM processing_jobs j WHERE j.status='succeeded' AND j.completed_at IS NOT NULL"
    )

    def stats(values) -> dict:
        v = [d for d in values if d is not None]
        return {
            "count": len(v),
            "p50": pct(v, 0.5),
            "p95": pct(v, 0.95),
            "max": round(max(v), 3) if v else None,
        }

    return {
        "by_status": {
            k: q.get(k, 0) for k in ("queued", "running", "succeeded", "needs_human", "failed")
        },
        "retries": q.get("retries", 0),
        "expired_leases": q.get("expired_leases", 0),
        "in_flight_by_stage": by_stage,
        # from the moment the last reading began; the time spent in the queue is counted apart
        "processing_seconds": stats(
            _secs(r["began"] or r["created_at"], r["completed_at"]) for r in done
        ),
        "waiting_seconds": stats(_secs(r["created_at"], r["began"]) for r in done),
    }


def supervisor_metrics(svc) -> dict:
    db = svc.db
    runs = {
        r["status"]: int(r["n"])
        for r in db.run("SELECT status, COUNT(*) AS n FROM supervisor_runs GROUP BY status")
    }
    modes = {
        r["mode"]: int(r["n"])
        for r in db.run(
            "SELECT mode, COUNT(*) AS n FROM agent_actions WHERE status<>'rejected' GROUP BY mode"
        )
    }
    for m in ("model", "deterministic", "sample", "unavailable", "human_review_required"):
        modes.setdefault(m, 0)
    by_action = {
        r["action"]: int(r["n"])
        for r in db.run(
            "SELECT action, COUNT(*) AS n FROM agent_actions WHERE status='succeeded' GROUP BY action"
        )
    }
    fallbacks = {
        r["fallback_reason"]: int(r["n"])
        for r in db.run(
            "SELECT fallback_reason, COUNT(*) AS n FROM agent_actions WHERE fallback_reason IS NOT NULL "
            "AND status<>'rejected' GROUP BY fallback_reason"
        )
    }
    rejected = {
        r["error_code"]: int(r["n"])
        for r in db.run(
            "SELECT error_code, COUNT(*) AS n FROM agent_actions WHERE status='rejected' GROUP BY error_code"
        )
    }
    failed = db.run("SELECT COUNT(*) AS n FROM agent_actions WHERE status='failed'")[0]["n"]
    return {
        "runs_by_status": runs,
        "actions_by_mode": modes,
        "succeeded_actions_by_type": by_action,
        "model_fallbacks": fallbacks,
        "model_proposals_rejected": rejected,
        "failed_actions": int(failed),
    }


def case_metrics(svc) -> dict:
    db = svc.db
    by = {
        r["status"]: int(r["n"])
        for r in db.run("SELECT status, COUNT(*) AS n FROM applications GROUP BY status")
    }
    total = sum(by.values())
    completed = by.get("decided", 0)
    pend = db.run("SELECT COUNT(*) AS n FROM case_assignments WHERE state='pending_assignment'")[0][
        "n"
    ]
    return {
        "total": total,
        "completed": completed,
        "pending": total - completed,
        "by_status": by,
        "pending_assignment": int(pend),
    }


def officer_metrics(svc, asg: AssignmentService) -> list[dict]:
    out = []
    for o in asg._officer_rows():
        load = asg.load_of(o["id"])
        cap = int(o["max_open_cases"] or asg.policy()["default_max_open"])
        out.append(
            {
                "officer_id": o["id"],
                "display_name": o["full_name"],
                "staff_level": o["staff_level"],
                "branch": o["branch"],
                "active": bool(o["is_active"]),
                "availability": o["availability"] or "available",
                "open_cases": load["open"],
                "weighted_load": load["weighted"],
                "max_open_cases": cap,
                "capacity_left": max(0, cap - load["open"]),
                "last_assigned_at": o["last_assigned_at"],
            }
        )
    out.sort(key=lambda x: (x["display_name"] or "", x["officer_id"]))
    return out


def assignment_metrics(svc) -> dict:
    db = svc.db
    kinds = {
        r["kind"]: int(r["n"])
        for r in db.run("SELECT kind, COUNT(*) AS n FROM assignment_events GROUP BY kind")
    }
    modes = {
        r["mode"]: int(r["n"])
        for r in db.run(
            "SELECT mode, COUNT(*) AS n FROM assignment_events WHERE kind='auto' GROUP BY mode"
        )
    }
    recent = [
        {
            "application_id": r["application_id"],
            "kind": r["kind"],
            "previous_officer_id": r["previous_officer_id"],
            "new_officer_id": r["new_officer_id"],
            "mode": r["mode"],
            "reason": r["reason"],
            "actor_role": r["actor_role"],
            "at": r["created_at"],
        }
        for r in db.run(
            "SELECT * FROM assignment_events ORDER BY created_at DESC, id DESC LIMIT 25"
        )
    ]
    return {
        "by_kind": {k: kinds.get(k, 0) for k in ("auto", "override", "pending")} | kinds,
        "auto_by_mode": modes,
        "recent": recent,
    }


def exception_metrics(svc, sup: Supervisor) -> list[dict]:
    db, now = svc.db, _now()
    out: list[dict] = []
    for r in db.run(
        # only the current files of open cases: a replaced file or a closed case is history
        "SELECT j.application_id,j.stage,j.status,j.attempts,j.failure_code,j.updated_at "
        "FROM processing_jobs j JOIN documents d ON d.id=j.document_id "
        "JOIN applications a ON a.id=j.application_id WHERE j.status IN ('needs_human','failed') "
        "AND d.superseded_at IS NULL AND a.status<>'decided' ORDER BY j.updated_at DESC LIMIT 500"
    ):
        out.append({"type": "job_" + r["status"], "application_id": r["application_id"], "stage": r["stage"],
                    "code": r["failure_code"], "attempts": r["attempts"], "at": r["updated_at"]})  # fmt: skip
    for r in db.run(
        "SELECT DISTINCT d.packet_id FROM decisions d JOIN applications a ON a.id=d.packet_id "
        "WHERE d.decision=? AND a.status<>'decided'",
        (ESCALATE,),
    ):
        if e := escalation(db, r["packet_id"]):
            out.append({"type": "case_escalated", "application_id": r["packet_id"], "code": e["reason"],
                        "by": e["officer"], "at": e["recorded_at"]})  # fmt: skip
    for r in db.run(
        "SELECT r.application_id,r.status,r.stop_reason,r.updated_at FROM supervisor_runs r "
        "JOIN applications a ON a.id=r.application_id WHERE r.status IN ('escalated','failed') "
        "AND a.status<>'decided' ORDER BY r.updated_at DESC LIMIT 500"
    ):
        out.append({"type": "supervisor_" + r["status"], "application_id": r["application_id"],
                    "code": r["stop_reason"], "at": r["updated_at"]})  # fmt: skip
    for r in db.run(
        "SELECT application_id,updated_at FROM supervisor_runs WHERE status='running' AND lease_expires_at<?",
        (now.isoformat(),),
    ):
        out.append({"type": "supervisor_stuck_lease", "application_id": r["application_id"], "at": r["updated_at"]})  # fmt: skip
    for r in db.run(
        "SELECT application_id,due_at,pending_since,retry_count FROM case_assignments WHERE state='pending_assignment'"
    ):
        overdue = bool(r["due_at"]) and r["due_at"] < now.isoformat()
        out.append({"type": "pending_assignment", "application_id": r["application_id"], "overdue": overdue,
                    "retries": r["retry_count"], "since": r["pending_since"]})  # fmt: skip
    return out


def worker_metrics(svc) -> dict:
    cut = (_now() - timedelta(seconds=90)).isoformat()
    ws = [
        {
            "worker_id": w["worker_id"],
            "alive": w["last_seen"] >= cut,
            "last_seen": w["last_seen"],
            "ocr_engine": w["ocr_engine"],
            "ai_mode": w["ai_mode"],
            "jobs_done": w["jobs_done"],
        }
        for w in svc.db.run("SELECT * FROM worker_heartbeats ORDER BY last_seen DESC LIMIT 50")
    ]
    alive = [w for w in ws if w["alive"]]
    return {
        "workers": ws,
        "alive": len(alive),
        "ocr_engines": sorted(
            {w["ocr_engine"] for w in alive if w["ocr_engine"] not in (None, "none")}
        ),
        "ai_modes": sorted({w["ai_mode"] for w in alive if w["ai_mode"]}),
        "pipeline_version": PIPELINE_VERSION,
    }


def evaluation_metrics() -> dict:
    """Reuses stored evaluation results if an evaluation run wrote them; otherwise says so."""
    p = (
        Path(os.environ.get("FINAI_EVAL_RESULTS", ""))
        if os.environ.get("FINAI_EVAL_RESULTS")
        else None
    )
    for cand in [p, Path("data/eval_results.json"), Path("reports/eval_results.json")]:
        if cand and cand.is_file():
            try:
                return {
                    "status": "available",
                    "source": cand.name,
                    "results": json.loads(cand.read_text(encoding="utf-8")),
                }
            except ValueError:
                return {"status": "unreadable", "source": cand.name}
    return {
        "status": "not_run",
        "note": "No stored evaluation results; run `python -m finai.eval`.",
    }


def decision_review(svc, limit: int = 50) -> list[dict]:
    rows = svc.db.run(
        "SELECT d.packet_id, d.seq, d.decision, d.reason, d.officer, d.recorded_at, a.assigned_officer_id, u.full_name "
        "FROM decisions d LEFT JOIN applications a ON a.id=d.packet_id "
        "LEFT JOIN users u ON u.id=a.assigned_officer_id ORDER BY d.recorded_at DESC LIMIT ?",
        (limit,),
    )
    return [
        {
            "application_id": r["packet_id"],
            "seq": r["seq"],
            "decision": r["decision"],
            "reason": r["reason"],
            "decided_by": r["officer"],
            "assigned_officer": r["full_name"],
            "decided_by_assigned_officer": r["full_name"] == r["officer"],
            "recorded_at": r["recorded_at"],
        }
        for r in rows
    ]


def recent_audit(audit, limit: int = 30) -> list[dict]:
    rows = audit.entries(300, 0)
    keep = [r for r in rows if str(r["action"]).startswith(AUDIT_PREFIXES)][:limit]
    return [
        {"id": r["id"], "action": r["action"], "target": r["target_id"], "actor_role": r["actor_role"],
         "details": r["details"], "at": r["created_at"]}
        for r in keep
    ]  # fmt: skip


# ---- owner/officer status ---------------------------------------------------------------------
def doc_status_key(d: dict, job: dict | None, app_status: str, requested: bool) -> str:
    if app_status == "decided":
        return "completed"
    if requested or d["stage"] in ("read_failed", "needs_attention"):
        return "additional_documents_required"
    if d["stage"] == "ready_for_officer":
        return "officer_review"
    if job and job["stage"] in ("investigation", "case_preparation") and job["status"] == "running":
        return "investigation"
    return {
        "saved": "received",
        "queued": "queued",
        "reading": "reading",
        "checking": "checking",
    }.get(d["stage"], "received")


def case_stage(keys: list[str], decided: bool) -> dict:
    if decided:
        k = "completed"
    elif not keys:
        return {"key": "awaiting_documents", "label": "Awaiting documents"}
    elif "additional_documents_required" in keys:
        k = "additional_documents_required"
    else:
        k = min(keys, key=lambda x: PROGRESS.index(x) if x in PROGRESS else 0)
    return {"key": k, "label": DOC_STATUS[k]}


def register_agentic(app: FastAPI, *, who, role, svc, auth, audit) -> Supervisor:
    sup = Supervisor(svc, svc.ai_queue)
    if svc.cfg.agentic_supervisor:
        svc.agentic = sup  # upload hooks and the worker loop now drive the supervisor
    asg = sup.assignments
    manager = Depends(role("manager"))
    officer = Depends(role("officer"))
    owner = Depends(role("owner"))

    def safe(payload):
        try:
            return output_gate(payload, business_pans_of(payload))
        except GateError:
            raise HTTPException(500, "Response withheld by the output gate.") from None

    def gated_staff(u):
        if u.role == "officer" and not u.is_active:
            raise HTTPException(403, "Account suspended.")

    # ---- roles ---------------------------------------------------------------------------------
    @app.get("/api/roles")
    def list_roles():
        return {"roles": roles.public_roles()}

    # ---- owner / officer / manager case status ------------------------------------------------
    @app.get("/api/applications/{app_id}/agentic")
    def agentic_status(app_id: str, u=Depends(who)):
        a = svc.get_for(u, app_id)
        internal = u.role != "owner"
        if u.role == "officer" and a["assigned_officer_id"] != u.id:
            internal = False  # triage-queue officers see the owner-safe view only
        jobs = {j["document_id"]: j for j in svc.ai_queue.for_application(app_id)}
        requested = {
            r["subject_key"].split(":")[1]
            for r in svc.db.run(
                "SELECT subject_key FROM communication_log WHERE application_id=? AND kind='replacement_request'",
                (app_id,),
            )
        }
        docs, keys = [], []
        for d in svc._owner_docs(app_id):
            k = doc_status_key(d, jobs.get(d["id"]), a["status"], d["id"] in requested)
            keys.append(k)
            docs.append(
                {
                    "id": d["id"],
                    "filename": d["original_filename"],
                    "status": k,
                    "status_label": DOC_STATUS[k],
                    "detail": d["stage_detail"] if k == "additional_documents_required" else None,
                    "updated_at": d["stage_at"],
                }
            )
        name = asg.display_name(a["assigned_officer_id"])
        out = {
            "application_id": app_id,
            "stage": case_stage(keys, a["status"] == "decided"),
            "documents": docs,
            "assigned_officer": {"display_name": name} if name else None,
            "timeline": sup.timeline(app_id, internal=False),
            "document_versions": [
                {
                    "logical_id": v["logical_id"],
                    "document_id": v["document_id"],
                    "version": v["version"],
                    "status": v["status"],
                }
                for v in versions(svc, app_id)
            ],
        }
        if internal:
            run = sup.run_row(app_id)
            ca = svc.db.run("SELECT * FROM case_assignments WHERE application_id=?", (app_id,))
            out["supervisor"] = {
                "run": run
                and {
                    k: run[k]
                    for k in (
                        "status",
                        "iteration",
                        "max_iterations",
                        "retries_used",
                        "retry_budget",
                        "stop_reason",
                        "started_at",
                        "updated_at",
                        "completed_at",
                    )
                },  # fmt: skip
                # opaque row ids are left out: random hex can look like a phone/Aadhaar number to the gate
                "actions": [
                    {k: v for k, v in x.items() if k != "id"}
                    for x in sup.timeline(app_id, internal=True)
                ],
                "rejected_proposals": sup.rejected(app_id),
            }
            out["assignment"] = {
                "state": (
                    ca[0]["state"]
                    if ca
                    else ("assigned" if a["assigned_officer_id"] else "unassigned")
                ),
                "officer": {"display_name": name} if name else None,
                "complexity": ca[0]["complexity"] if ca else None,
                "due_at": ca[0]["due_at"] if ca else None,
                "mode": ca[0]["mode"] if ca else None,
                "history": [
                    {
                        "kind": h["kind"],
                        "previous_officer": asg.display_name(h["previous_officer_id"]),
                        "new_officer": asg.display_name(h["new_officer_id"]),
                        "mode": h["mode"],
                        "reason": h["reason"],
                        "actor_role": h["actor_role"],
                        "created_at": h["created_at"],
                    }
                    for h in asg.history(app_id)
                ],
            }
            out["communications"] = [
                dict(r)
                for r in svc.db.run(
                    "SELECT kind, disposition, created_by, generation_mode, template_id, gate_result, created_at "
                    "FROM communication_log WHERE application_id=? ORDER BY created_at",
                    (app_id,),
                )
            ]
            out["jobs"] = [
                {k: v for k, v in j.items() if k != "id"}
                for j in svc.ai_queue.for_application(app_id)
            ]
            out["recommendation_overrides"] = [
                {k: r[k] for k in ("agent", "override_value", "reason", "created_at")}
                for r in svc.db.run(
                    "SELECT * FROM recommendation_overrides WHERE application_id=? ORDER BY created_at",
                    (app_id,),
                )
            ]
        return safe(out)

    @app.post("/api/applications/{app_id}/documents/{doc_id}/replace")
    def replace(app_id: str, doc_id: str, file: Annotated[UploadFile, File()], u=owner):
        from finai.api.case_routes import replace_document  # the one flow that also keeps history

        data = file.file.read(svc.cfg.direct_upload_max + 1)
        r = replace_document(svc, u, app_id, doc_id, file.filename or "", file.content_type, data)
        return safe({k: r[k] for k in ("id", "replaces", "version", "original_filename", "stage")})

    @app.post("/api/applications/{app_id}/supervisor/run")
    def run_supervisor(app_id: str, u=Depends(who)):
        svc.get_for(u, app_id)
        if u.role == "owner":
            raise HTTPException(403, "Officers and managers only.")
        sup.on_upload(app_id, "manual")
        return sup.tick(app_id, actor=u)

    # ---- notifications -------------------------------------------------------------------------
    @app.get("/api/notifications")
    def notifications(unread_only: bool = False, u=Depends(who)):
        rows = svc.db.run(
            "SELECT id, application_id, kind, body, created_at, read_at FROM notifications WHERE user_id=? "
            "ORDER BY created_at DESC LIMIT 100",
            (u.id,),
        )
        items = [dict(r) for r in rows if not (unread_only and r["read_at"])]
        return safe({"notifications": items, "unread": sum(1 for r in rows if not r["read_at"])})

    @app.post("/api/notifications/{nid}/read")
    def notification_read(nid: str, u=Depends(who)):
        rows = svc.db.run(
            "UPDATE notifications SET read_at=? WHERE id=? AND user_id=? RETURNING id",
            (_now().isoformat(), nid, u.id),
        )
        if not rows:
            raise HTTPException(404, "Unknown notification.")
        return {"read": True}

    # ---- officer self-service ------------------------------------------------------------------
    @app.get("/api/officer/assigned")
    def assigned(u=officer):
        gated_staff(u)
        rows = svc.db.run(
            "SELECT * FROM applications WHERE assigned_officer_id=? AND status<>'decided' ORDER BY created_at",
            (u.id,),
        )
        cases = [svc.public(dict(r), internal=True) for r in rows]
        for c in cases:
            c.pop("assigned_officer_id", None)  # it is always the caller; hex ids trip the gate
        return safe({"cases": cases})

    @app.get("/api/officer/availability")
    def my_availability(u=officer):
        return asg.profile(u.id)

    @app.patch("/api/officer/availability")
    def set_my_availability(b: SelfAvailabilityIn, u=officer):
        gated_staff(u)
        asg.upsert_profile(u.id, b.availability)
        audit.append(
            u.id,
            u.role,
            "officer.availability",
            u.id,
            {"availability": b.availability, "self": True},
        )
        asg.retry_pending()
        return asg.profile(u.id)

    # ---- manager: operations -------------------------------------------------------------------
    @app.get("/api/manager/ops/overview")
    def overview(u=manager):
        return {
            "generated_at": _now().isoformat(),
            "cases": case_metrics(svc),
            "jobs": job_metrics(svc),
            "supervisor": supervisor_metrics(svc),
            "officers": officer_metrics(svc, asg),
            "assignments": assignment_metrics(svc),
            "exceptions": exception_metrics(svc, sup),
            "workers": worker_metrics(svc),
            "evaluation": evaluation_metrics(),
            "assignment_policy": asg.policy(),
            "recent_audit": recent_audit(audit),
        }

    @app.get("/api/manager/ops/jobs")
    def ops_jobs(status: str | None = None, limit: int = 100, u=manager):
        sql = ("SELECT id,application_id,document_id,stage,status,attempts,max_attempts,failure_code,created_at,"
               "updated_at,completed_at FROM processing_jobs")  # fmt: skip
        args: tuple = ()
        if status:
            sql += " WHERE status=?"
            args = (status,)
        rows = svc.db.run(
            sql + " ORDER BY updated_at DESC LIMIT ?", (*args, min(max(limit, 1), 500))
        )
        return {"metrics": job_metrics(svc), "jobs": [dict(r) for r in rows]}

    @app.get("/api/manager/ops/supervisor/runs")
    def ops_runs(status: str | None = None, limit: int = 100, u=manager):
        sql = ("SELECT id,application_id,status,trigger,iteration,max_iterations,retries_used,retry_budget,"
               "stop_reason,started_at,updated_at,completed_at FROM supervisor_runs")  # fmt: skip
        args: tuple = ()
        if status:
            sql += " WHERE status=?"
            args = (status,)
        rows = svc.db.run(
            sql + " ORDER BY updated_at DESC LIMIT ?", (*args, min(max(limit, 1), 500))
        )
        return {"metrics": supervisor_metrics(svc), "runs": [dict(r) for r in rows]}

    @app.get("/api/manager/ops/supervisor/runs/{app_id}")
    def ops_run(app_id: str, u=manager):
        run = sup.run_row(app_id)
        if run is None:
            raise HTTPException(404, "No supervisor run for that application.")
        return {
            "run": run,
            "actions": sup.timeline(app_id, internal=True),
            "rejected_proposals": sup.rejected(app_id),
        }

    @app.post("/api/manager/ops/supervisor/tick")
    def ops_tick(u=manager):
        assigned = asg.retry_pending()  # first: a tick retries them too, and would report none
        return {"runs_with_actions": sup.tick_due(), "pending_assignments_assigned": assigned}

    @app.get("/api/manager/ops/officers")
    def ops_officers(u=manager):
        return {"officers": officer_metrics(svc, asg), "policy": asg.policy()}

    @app.patch("/api/manager/ops/officers/{officer_id}/availability")
    def ops_availability(officer_id: str, b: AvailabilityIn, u=manager):
        return asg.set_availability(u, officer_id, b.availability, b.max_open_cases)

    @app.get("/api/manager/ops/assignments")
    def ops_assignments(u=manager):
        return assignment_metrics(svc)

    @app.post("/api/manager/ops/assignments/retry")
    def ops_retry(u=manager):
        return {"assigned": asg.retry_pending()}

    @app.post("/api/manager/ops/applications/{app_id}/reassign")
    def ops_reassign(app_id: str, b: ReassignIn, u=manager):
        return asg.override(u, app_id, b.officer_id, b.reason)

    @app.post("/api/manager/ops/applications/{app_id}/recommendation-override")
    def ops_rec_override(app_id: str, b: RecommendationOverrideIn, u=manager):
        svc.row(app_id)
        prior = _prior_recommendation(svc, sup, app_id, b.agent)
        oid = "ovr-" + os.urandom(6).hex()
        svc.db.run(
            "INSERT INTO recommendation_overrides(id,application_id,agent,prior_json,override_value,reason,"
            "actor_user_id,created_at) VALUES(?,?,?,?,?,?,?,?)",
            (
                oid,
                app_id,
                b.agent,
                json.dumps(prior, default=str)[:4000],
                b.value.strip(),
                b.reason.strip(),
                u.id,
                _now().isoformat(),
            ),
        )
        audit.append(u.id, u.role, "recommendation.override", app_id,
                     {"agent": b.agent, "reason": b.reason.strip(), "prior": prior})  # fmt: skip
        return {"id": oid, "application_id": app_id, "agent": b.agent, "prior": prior}

    @app.get("/api/manager/ops/exceptions")
    def ops_exceptions(u=manager):
        return {"exceptions": exception_metrics(svc, sup)}

    @app.get("/api/manager/ops/workers")
    def ops_workers(u=manager):
        return worker_metrics(svc)

    @app.get("/api/manager/ops/evaluation")
    def ops_eval(u=manager):
        return evaluation_metrics()

    @app.get("/api/manager/ops/decisions")
    def ops_decisions(limit: int = 50, u=manager):
        return {"decisions": decision_review(svc, min(max(limit, 1), 200))}

    @app.get("/api/manager/ops/audit")
    def ops_audit(limit: int = 30, u=manager):
        return {"entries": recent_audit(audit, min(max(limit, 1), 100)), "chain": audit.verify()}

    # ---- manager: role migration ---------------------------------------------------------------
    @app.get("/api/manager/ops/role-migrations")
    def mig_list(u=manager):
        return {"roles": roles.public_roles(), "migrations": roles.list_migrations(svc.db)}

    @app.post("/api/manager/ops/role-migrations/plan")
    def mig_plan(u=manager):
        created = roles.plan_migrations(svc.db)
        audit.append(u.id, u.role, "role.migration.plan", None, {"created": len(created)})
        return {"created": created, "migrations": roles.list_migrations(svc.db)}

    @app.post("/api/manager/ops/role-migrations/{mid}/decide")
    def mig_decide(mid: str, b: MigrationDecisionIn, u=manager):
        try:
            return roles.decide_migration(svc.db, audit, u, mid, b.approve, b.reason)
        except roles.MigrationError as e:
            return JSONResponse({"detail": e.message}, status_code=e.status)

    app.state.supervisor = sup
    app.state.assignments = asg
    return sup


def _prior_recommendation(svc, sup: Supervisor, app_id: str, agent: str) -> dict:
    """The agent's stored recommendation at the moment it is overridden. Never modified."""
    if agent == "supervisor":
        t = [a for a in sup.timeline(app_id, internal=True) if a["status"] == "succeeded"]
        last = t[-1] if t else None
        return (
            {"action": last["action"], "mode": last["mode"], "explanation": last["explanation"]}
            if last
            else {}
        )
    if agent == "investigator":
        r = svc.db.run("SELECT outcome_json FROM ai_case_results WHERE application_id=?", (app_id,))
        rep = (
            (json.loads(r[0]["outcome_json"]).get("report") or {})
            if r and r[0]["outcome_json"]
            else {}
        )
        return {
            "recommended_next_action": rep.get("recommended_next_action"),
            "summary": str(rep.get("summary", ""))[:300],
        }
    run = svc.run_row(app_id) or {}
    cp = run.get("case_partner") or {}
    return {"keys": sorted(cp)[:10], "officer_questions": (cp.get("officer_questions") or [])[:5]}
