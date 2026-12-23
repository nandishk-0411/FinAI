"""Payload builders for the owner and officer case views. Pure assembly of stored facts."""

from __future__ import annotations

from finai.ai import PIPELINE_VERSION, visits
from finai.ai import case_facts as cf
from finai.ai.case_status import VERIFICATION_NOTE, for_staff, progress
from finai.ai.report import final_summary, owner_progress_summary, requirements
from finai.ai.wording import label, sentence
from finai.ai.worker import TRANSIENT_MODEL_ERRORS

EXCEPTION_STATUSES = ("discrepancy_found", "unable_to_read")


def type_label(e: dict) -> str:
    """What to call the file. Never "being identified" once reading has ended, however it ended."""
    kind = (e["extraction"] or {}).get("doc_type")
    if kind and kind != "unknown":
        return sentence(label(kind))
    if kind is None and e["outcome"]["code"] in ("waiting", "reading"):
        was = e["previous"][-1]["old_doc_type"] if e["previous"] else None
        if was and was != "unknown":
            return f"Replacement for your {label(was)}"
        return "Type shown once it is read"
    return "Type not recognised"


def _doc_owner(e: dict, locked: bool) -> dict:
    d, o = e["doc"], e["outcome"]
    return {
        "document_id": d["id"],
        "filename": d["original_filename"],
        "document_type": sentence(label(e["extraction"]["doc_type"])) if e["extraction"] else None,
        "type_label": type_label(e),
        "version": e["version"],
        "uploaded_at": d["created_at"],
        "size_bytes": d["size_bytes"],
        "status": {"code": o["code"], "label": o["label"], "detail": o["detail"]},
        "verification": VERIFICATION_NOTE,
        "final_decision": "Not part of document checks. Only a KYC Officer decides.",
        "needs_replacement": o["needs_replacement"],
        "can_replace": not locked,
        "failure_reason": o["detail"] if o["needs_replacement"] else None,
        "history": [
            {
                "version": i + 1,
                "filename": r["old_filename"],
                "uploaded_at": r["old_uploaded_at"],
                "replaced_at": r["replaced_at"],
            }
            for i, r in enumerate(e["previous"])
        ]
        + [
            {
                "version": e["version"],
                "filename": d["original_filename"],
                "uploaded_at": d["created_at"],
                "replaced_at": None,
                "current": True,
            }
        ],
    }


def owner_list_item(facts: dict) -> dict:
    app, st = facts["app"], facts["stage"]
    return {
        "application_id": app["id"],
        "business_name": app["business_name"],
        "stage": st.stage,
        "stage_slug": st.slug,
        "progress_percent": progress(st.stage),
        "documents": len(facts["docs"]),
        "outstanding_requirements": len(requirements(facts)),
        "assigned_officer": facts["officer_name"],
        "created_at": app["created_at"],
        "updated_at": app["updated_at"],
    }


AI_DOWN = (
    "AI processing is temporarily unavailable. The document checks are complete; the AI review is "
    "pending and will be retried automatically."
)


def owner_overview(facts: dict, transport=None, allow_external=False) -> dict:
    app, st = facts["app"], facts["stage"]
    timeline, said = [], {}
    for e in facts.get("timeline", []):
        # the same thing said again about the same file (or the case) is one activity, not two
        if said.get(e["document_id"]) == e["detail"]:
            continue
        said[e["document_id"]] = e["detail"]
        timeline.append(
            {
                "stage": e["stage"],
                "detail": e["detail"],
                "at": e["created_at"],
                "document_id": e["document_id"],
            }
        )
    return {
        **owner_list_item(facts),
        "journey_type": app["journey_type"],
        "stage_detail": st.public(),
        "stages": [
            {  # the replacement step is a side branch: shown as reached only while the case is there
                "name": n,
                "reached": i + 1 <= st.index
                and (n != "Additional Documents Required" or st.stage == n),
            }
            for i, n in enumerate(
                (
                    "Received",
                    "Queued",
                    "Reading",
                    "Checking",
                    "Investigation",
                    "Additional Documents Required",
                    "Officer Review",
                    "Completed",
                )
            )
        ],
        "assigned_officer": facts["officer_name"],
        "documents_detail": [_doc_owner(e, st.stage == "Completed") for e in facts["entries"]],
        "progress_summary": owner_progress_summary(facts, transport, allow_external),
        "outstanding": requirements(facts),
        "replacement_history": [
            {
                "filename": r["old_filename"],
                "replaced_at": r["replaced_at"],
                "replacement_document_id": r["new_document_id"],
            }
            for r in facts["replacements"]
        ],
        "final_summary": final_summary(facts),
        "timeline": timeline,
        "pipeline_version": PIPELINE_VERSION,
        "note": "Document checks are not an official verification and not the bank's decision.",
    }


# ---- officer ---------------------------------------------------------------------------------
def case_flags(facts: dict) -> dict:
    exc = [c for c in facts["checks"] if c["status"] in EXCEPTION_STATUSES]
    # a replaced file's failed reading is history, not something still wrong with the case
    bad_jobs = [
        e["job"]
        for e in facts["entries"]
        if e["job"] and e["job"]["status"] in ("needs_human", "failed")
    ]
    return {
        "exceptions": len(exc) + len(bad_jobs),
        "needs_replacement": sum(e["outcome"]["needs_replacement"] for e in facts["entries"]),
        "failed_jobs": len(bad_jobs),
    }


def inbox_item(facts: dict) -> dict:
    app, st = facts["app"], facts["stage"]
    flags = case_flags(facts)
    last = facts["decisions"][-1] if facts["decisions"] else None
    return {
        "application_id": app["id"],
        "business_name": app["business_name"],
        "stage": st.stage,
        "status": app["status"],
        "documents": len(facts["docs"]),
        "exceptions": flags["exceptions"],
        "needs_replacement": flags["needs_replacement"],
        "awaiting_customer": st.stage == "Additional Documents Required",
        "pending_review": st.stage == "Officer Review",
        "decided": app["status"] == "decided",
        "escalated": st.reason == "escalated",
        "last_decision": last["decision"] if last else None,
        "ai_status": (facts["outcome"] or {}).get("status", "not_run"),
        "submitted_at": app["created_at"],
        "updated_at": app["updated_at"],
    }


def _doc_requests(facts: dict) -> list[dict]:
    """Officer-made replacement requests: pending while that document is still the current version,
    `replaced` once the owner supplied a newer one."""
    current = {d["id"]: d for d in facts["docs"]}
    names = {r["old_document_id"]: r["old_filename"] for r in facts["replacements"]}
    return [
        {
            "request_id": r["id"],
            "document_id": r["document_id"],
            "filename": (current.get(r["document_id"]) or {}).get("original_filename")
            or names.get(r["document_id"]),
            "reason": r["reason"],
            "requested_by": r["requested_by"],
            "at": r["created_at"],
            "status": "pending" if r["document_id"] in current else "replaced",
        }
        for r in facts.get("doc_requests", [])
    ]


def workspace(facts: dict, svc, app_id: str) -> dict:
    app = facts["app"]
    briefing = facts["briefing"]
    docs = []
    for e in facts["entries"]:
        d, ex = e["doc"], e["extraction"] or {}
        findings = [
            {
                "kind": c["kind"],
                "status": c["status"],
                "detail": cf.masked(c["detail"]),
                "evidence": c["evidence_ids"],
            }
            for c in facts["checks"]
            if any(x.startswith(d["id"] + ":") for x in c.get("evidence_ids", []))
        ]
        job = e["job"]
        docs.append(
            {
                "document_id": d["id"],
                "filename": d["original_filename"],
                "mime_type": d["mime_type"],
                "type": ex.get("doc_type", "unknown"),
                "version": e["version"],
                "uploaded_at": d["created_at"],
                "sha256": d["sha256"],
                "stage": d["stage"],
                "check_outcome": for_staff(e["outcome"]),
                "verification": VERIFICATION_NOTE,
                "reading": {
                    "status": ex.get("status"),
                    # explicit, never null: "not_read" until an extraction exists, else the status
                    "state": ex.get("status") or "not_read",
                    "pages": ex.get("read", {}).get("pages", []),
                    "reasons": ex.get("read", {}).get("reasons", []),
                    "warnings": ex.get("read", {}).get("warnings", []),
                },
                "findings": findings,
                "job": job
                and {
                    "status": job["status"],
                    "stage": job["stage"],
                    "attempts": job["attempts"],
                    "failure_code": job["failure_code"],
                },
                "masked_view_url": f"/api/officer/cases/{app_id}/documents/{d['id']}/masked",
                "previous_versions": [
                    {
                        "version": i + 1,
                        "document_id": r["old_document_id"],
                        "filename": r["old_filename"],
                        "sha256": r["old_sha256"],
                        "type": r["old_doc_type"],
                        "uploaded_at": r["old_uploaded_at"],
                        "replaced_at": r["replaced_at"],
                        "reading_summary": cf.loads(r["old_summary_json"]),
                    }
                    for i, r in enumerate(e["previous"])
                ],
            }
        )
    last = facts["decisions"][-1] if facts["decisions"] else None
    chats = cf.messages_for(svc, app_id, "owner")
    return {
        "application": {
            "id": app["id"],
            "business_name": app["business_name"],
            "journey_type": app["journey_type"],
            "entity_type": facts["entity_type"],
            "status": app["status"],
            "submitted_at": app["created_at"],
            "updated_at": app["updated_at"],
            "assigned_officer": facts["officer_name"],
        },
        "stage": facts["stage"].public(),
        "flags": case_flags(facts),
        "documents": docs,
        "ai_brief": briefing,
        "ai_status": {
            "notice": AI_DOWN
            if (facts["outcome"] or {}).get("error_code") in TRANSIENT_MODEL_ERRORS
            else None,
            "status": (facts["outcome"] or {}).get("status", "not_run"),
            "mode": (facts["ai"] or {}).get("mode", "not_run"),
            "provider": (facts["ai"] or {}).get("provider"),
            "model": (facts["ai"] or {}).get("model"),
        },
        "checks": facts["checks"],
        "exceptions": [c for c in facts["checks"] if c["status"] in EXCEPTION_STATUSES],
        "missing_document_types": facts["missing_types"],
        "evidence_references": cf.evidence_refs(facts),
        "replacement_requests": [
            {
                "decision": d["decision"],
                "reason": d["reason"],
                "by": d["officer"],
                "at": d["recorded_at"],
            }
            for d in facts["decisions"]
            if d["decision"] == "REQUEST_RESCAN"
        ],
        "document_replacement_requests": _doc_requests(facts),
        "replacement_history": [
            {
                "old_document_id": r["old_document_id"],
                "new_document_id": r["new_document_id"],
                "old_filename": r["old_filename"],
                "replaced_at": r["replaced_at"],
            }
            for r in facts["replacements"]
        ],
        "customer_communication": [m for m in chats if not m["is_draft"]],
        "customer_drafts": [m for m in chats if m["is_draft"]],
        "decision": last
        and {
            "outcome": last["decision"],
            "at": last["recorded_at"],
            "by": last["officer"],
            "reason": cf.masked(last["reason"]),  # officer-visible only; never in owner views
        },
        "case_partner": visits.view(svc, app_id),
        "corrections": [
            {
                **{k: c[k] for k in ("field_name", "corrected_value", "reason", "created_at")},
                "document_id": c["document_id"],
            }
            for c in facts["corrections"]
        ],
        "jobs": facts["jobs"],
        "pipeline_version": PIPELINE_VERSION,
        "human_review_required": True,
        "original_access": "Originals open only through the separately authorised, audited action.",
    }
