"""Consolidated KYC report and owner-safe narratives.

Facts are assembled deterministically from stored records (case_facts). The only model-written
part is a short narrative, labelled with the mode that wrote it, validated and falling back to a
template. Two views are produced from the same facts: the OFFICER view (full, evidence-linked) and
the CUSTOMER view, which never contains internal investigation detail, check kinds, risk wording,
evidence ids, officer notes or model/provider details.
"""

from __future__ import annotations

import hashlib
import json
import re
from datetime import UTC, datetime

from pydantic import BaseModel, Field

from finai.agent3.gate import APPROVAL, client_safe
from finai.agents.reply_assistant import PROMISE
from finai.ai import PIPELINE_VERSION
from finai.ai import case_facts as cf
from finai.ai.case_status import VERIFICATION_NOTE, for_staff
from finai.ai.llm import LlmError, Transport, structured_call
from finai.ai.privacy import PrivacyBlocked, PrivacyGate
from finai.ai.wording import count, label
from finai.ids import opaque_id

DECISION_WORDS = {
    "APPROVE": "Your reviewer has approved this application.",
    "REQUEST_RESCAN": "Your reviewer needs clearer or additional documents.",
    "ESCALATE_HARD_FAIL": "Your application has been referred for further review.",
}
NEXT_STEPS = {
    "APPROVE": "The bank will contact you about the next steps.",
    "ESCALATE_HARD_FAIL": "The bank will contact you if anything more is needed.",
}
_FALSE_VERIFIED = re.compile(r"\b(?:officially|externally|independently)\s+verified\b", re.I)


class _Text(BaseModel):
    text: str = Field(min_length=1, max_length=1200)


# ---- model narrative (optional, validated, labelled) ----------------------------------------
def _ask(
    transport: Transport | None, allow_external: bool, system: str, payload: dict, *, owner: bool
) -> tuple[str | None, dict]:
    """(text or None, meta). Never raises: any problem means the template is used instead."""
    if transport is None:
        return None, {"mode": "deterministic"}
    if transport.external and not allow_external:
        return None, {"mode": "deterministic", "note": "external model not permitted"}
    try:
        PrivacyGate().egress_check(payload)
        out = structured_call(transport, system, payload, _Text).text.strip()
    except PrivacyBlocked:
        return None, {"mode": "deterministic", "note": "privacy gate blocked the model call"}
    except LlmError as e:
        return None, {"mode": "unavailable", "note": f"model unavailable ({e.code})"}
    bad = (
        (owner and _OWNER_UNSUPPORTED.search(out))
        or APPROVAL.search(out)
        or PROMISE.search(out)
        or _FALSE_VERIFIED.search(out)
        or (owner and not client_safe(out))
    )
    if bad:
        return None, {"mode": "unavailable", "note": "model text rejected by the output checks"}
    out = cf.masked(out)
    return out, {"mode": transport.mode, "provider": transport.name, "model": transport.model}


# said by a model in live testing, and not something the case record can support
_OWNER_UNSUPPORTED = re.compile(
    r"\bloan\b|\bcredit\b|\bunderwrit|\b(?:all|everything)\b[^.]{0,40}\b(?:documents?|required|necessary)\b"
    r"|\b(?:documents?|everything)\b[^.]{0,30}\bcomplete\b",
    re.I,
)

OWNER_SYSTEM = (
    "You write a short, warm progress note for a small-business owner applying to a bank. Use only "
    "the JSON facts. Two or three plain sentences. Never predict or promise an outcome, never say "
    "anything is approved or verified, never mention scores, checks by name, flags or internal "
    "terms. This is identity and business onboarding (KYC), not lending: never mention loans, "
    "credit or a loan officer; the person is a KYC officer. Never say that all documents, or all "
    'required documents, have been received. Reply as JSON: {"text": str}.'
)
OFFICER_SYSTEM = (
    "You write a neutral narrative paragraph for a bank officer's KYC report, using only the JSON "
    "facts (document types are labels, names are masked). Say what was read, what is consistent, "
    "what is unresolved and what is NOT verified against official sources. Never recommend "
    'approval or rejection, never claim external verification. Reply as JSON: {"text": str}.'
)

_cache: dict[str, tuple[str, dict]] = {}


def asked_for(reason: str) -> str:
    """What the owner is told when an officer asks for more documents: the officer's own words, or
    the general sentence when those words hold something an owner must not be sent."""
    from finai.ai.communication import gates

    words = " ".join((reason or "").split())
    if not words or gates(words):
        return "Your KYC officer asked for clearer or additional documents."
    return f"Your KYC officer asked for more documents: {words}"


def requirements(facts: dict) -> list[dict]:
    """What the owner still has to do, in owner-safe words, from stored facts."""
    out: list[dict] = []
    if facts["stage"].stage == "Completed":
        return out  # files are locked once a decision is recorded
    for e in facts["entries"]:
        if e["outcome"]["needs_replacement"]:
            out.append(
                {
                    "kind": "replace_document",
                    "document_id": e["doc"]["id"],
                    "message": "Please upload a clearer copy of this document."
                    if e["outcome"]["code"] != "replacement_requested"
                    else e["outcome"]["detail"],
                    "blocking": e["outcome"]["code"]
                    in ("replace_required", "replacement_requested"),
                }
            )
    # the generic reminder only when no file-specific item already says what to send
    if facts["stage"].reason == "rescan_requested" and not out:
        out.append(
            {
                "kind": "rescan_requested",
                "document_id": None,
                "message": asked_for(
                    facts["decisions"][-1]["reason"] if facts["decisions"] else ""
                ),
                "blocking": True,
            }
        )
    elif facts["ai"] and facts["missing_types"] and facts["app"]["status"] != "decided":
        for t in facts["missing_types"]:
            out.append(
                {
                    "kind": "provide_document",
                    "document_id": None,
                    "document_type": t,
                    "message": f"Please provide your {label(t)}.",
                    "blocking": True,
                }
            )
    return out


def owner_progress_summary(
    facts: dict, transport: Transport | None = None, allow_external: bool = False
) -> dict:
    stage = facts["stage"]
    reqs = requirements(facts)
    outcome_counts: dict[str, int] = {}
    for e in facts["entries"]:
        outcome_counts[e["outcome"]["code"]] = outcome_counts.get(e["outcome"]["code"], 0) + 1
    parts = [stage.message]
    if facts["entries"]:
        ok = outcome_counts.get("readable_consistent", 0)
        parts.append(
            f"{count(len(facts['entries']), 'document')} received"
            + (f"; {ok} read clearly" if ok else "")
            + "."
        )
    if reqs:
        need = "needs" if len(reqs) == 1 else "need"
        parts.append(f"{count(len(reqs), 'item')} {need} your attention.")
    if stage.stage != "Completed":
        parts.append("A KYC Officer makes the final decision.")
    template = " ".join(parts)
    payload = {
        "stage": stage.stage,
        "documents": [
            {
                "type": e["extraction"]["doc_type"] if e["extraction"] else "unknown",
                "outcome": e["outcome"]["label"],
            }
            for e in facts["entries"]
        ],
        "outstanding_items": len(reqs),
        "officer_assigned": bool(facts["officer"]),
    }
    key = hashlib.sha256(
        json.dumps([payload, getattr(transport, "model", None)], sort_keys=True).encode()
    ).hexdigest()
    if key in _cache:
        text, meta = _cache[key]
        return {"text": text, **meta}
    text, meta = _ask(transport, allow_external, OWNER_SYSTEM, payload, owner=True)
    if text is None:
        out = (template, {"mode": meta["mode"], "note": meta.get("note")})
        meta = out[1]
        text = template
    if len(_cache) > 256:
        _cache.clear()
    _cache[key] = (text, meta)
    return {"text": text, **meta}


def final_summary(facts: dict) -> dict:
    """Customer-facing case summary. Available only once the case is decided."""
    last = facts["decisions"][-1] if facts["decisions"] else None
    if not last or facts["app"]["status"] != "decided":
        return {"available": False, "message": "Your case has not been decided yet."}
    return {
        "available": True,
        "outcome": last["decision"],
        "message": DECISION_WORDS.get(last["decision"], "A decision was recorded."),
        "next_steps": NEXT_STEPS.get(last["decision"], ""),
        "recorded_at": last["recorded_at"],
        "reviewed_by": facts["officer_name"],
        "documents_reviewed": [
            {
                "document_id": e["doc"]["id"],
                "filename": e["doc"]["original_filename"],
                "check_outcome": e["outcome"]["label"],
                "verification": VERIFICATION_NOTE,
            }
            for e in facts["entries"]
        ],
        "note": "Document checks show whether files were readable and consistent. They are not "
        "an official verification.",
    }


# ---- the report -------------------------------------------------------------------------------
def _fingerprint(facts: dict) -> str:
    basis = {
        "docs": [(d["id"], d["sha256"], d["stage"]) for d in facts["docs"]],
        "dec": [(d["seq"], d["decision"]) for d in facts["decisions"]],
        "ai": facts["ai"]["updated_at"] if facts["ai"] else None,
        "rep": [r["id"] for r in facts["replacements"]],
        "cor": [c["id"] for c in facts["corrections"]],
        "off": facts["app"].get("assigned_officer_id"),
        "stage": facts["stage"].slug,
    }
    return hashlib.sha256(json.dumps(basis, sort_keys=True, default=str).encode()).hexdigest()[:32]


def _verification_block(facts: dict) -> dict:
    kinds = {c["kind"]: c for c in facts["checks"]}
    sources = [
        {
            "source": "Document format and checksum rules",
            "performed": any(c["status"] == "format_checked" for c in facts["checks"]),
            "proves": "The identifier has a valid shape/check character. It does not prove the "
            "number is registered to this business.",
            "otherwise": "No number in this case passed a format rule.",
        },
        {
            "source": "Cross-document consistency",
            "performed": any(c["kind"].endswith(("match", "consistency")) for c in facts["checks"]),
            "proves": "Values were compared between the documents supplied; any that disagree are "
            "listed above.",
            "otherwise": "Fewer than two documents share a value to compare.",
        },
        {
            "source": "Synthetic mock registry",
            "performed": any(c.get("synthetic") for c in facts["checks"]),
            "proves": "Demo data only; not an official register.",
            "otherwise": "Not used for this case.",
        },
        {"source": "GSTN portal", "performed": False, "proves": "Not consulted in this build."},
        {
            "source": "Income Tax Department PAN service",
            "performed": False,
            "proves": "Not consulted in this build.",
        },
        {
            "source": "Issuing bank confirmation of statements",
            "performed": False,
            "proves": "Not consulted in this build.",
        },
    ]
    for s in sources:
        other = s.pop("otherwise", None)
        if other and not s["performed"]:
            s["proves"] = other
    unverified = []
    for doc_id, ex in facts["exts"].items():
        for f in ex["fields"]:
            if f["verification"] in ("format_checked", "not_verified") and f["name"] in (
                "pan",
                "gstin",
                "bank_account",
                "legal_name",
                "business_name",
            ):
                unverified.append(
                    {
                        "document_id": doc_id,
                        "field": f["name"],
                        "status": f["verification"],
                        "evidence_id": f["evidence"]["evidence_id"],
                        "statement": "Format checked only; not confirmed with the issuing authority."
                        if f["verification"] == "format_checked"
                        else "Not verified.",
                    }
                )
    return {
        "externally_verified": False,
        "sources": sources,
        "unverified_items": unverified,
        "external_check": kinds.get("external_verification", {}).get("status", "not_verified"),
    }


def _issues(facts: dict) -> tuple[list[dict], list[dict]]:
    unresolved = [
        {
            "kind": c["kind"],
            "status": c["status"],
            "detail": c["detail"],
            "evidence": c["evidence_ids"],
        }
        for c in facts["checks"]
        if c["status"] in ("discrepancy_found", "unable_to_read")
        and c["kind"] != "document_completeness"  # each missing paper has its own line below
    ]
    unresolved += [
        {
            "kind": "missing_document",
            "status": "missing",
            "detail": f"Missing: {label(t)}",
            "evidence": [],
        }
        for t in facts["missing_types"]
    ]
    resolved = [
        {
            "kind": "document_replaced",
            "detail": f"{r['old_filename']} was replaced; the earlier version was kept in history.",
            "at": r["replaced_at"],
        }
        for r in facts["replacements"]
    ] + [
        {
            "kind": "officer_correction",
            "detail": f"Reading of '{label(c['field_name'])}' corrected by an officer: {c['reason']}",
            "at": c["created_at"],
        }
        for c in facts["corrections"]
    ]
    return unresolved, resolved


def _officer_template(facts: dict) -> str:
    n = len(facts["entries"])
    ok = sum(e["outcome"]["code"] == "readable_consistent" for e in facts["entries"])
    bad = sum(e["outcome"]["needs_replacement"] for e in facts["entries"])
    disc = sum(c["status"] == "discrepancy_found" for c in facts["checks"])
    miss = len(facts["missing_types"])
    return (
        f"{count(n, 'document')} received for {facts['app']['business_name']}: {ok} readable and "
        f"consistent, {bad} needing a clearer copy. {disc} discrepancy check(s) open and {miss} "
        "required document type(s) missing. Nothing here has been verified against an official "
        "source. This report records findings only; a KYC Officer makes the decision."
    )


def build_report(
    svc,
    queue,
    app_id: str,
    transport: Transport | None = None,
    allow_external: bool = False,
    facts: dict | None = None,
) -> dict:
    facts = facts or cf.load(svc, queue, app_id)
    app, ai = facts["app"], facts["ai"]
    last = facts["decisions"][-1] if facts["decisions"] else None
    final = last if last and app["status"] == "decided" else None
    unresolved, resolved = _issues(facts)
    now = datetime.now(UTC).isoformat()
    # narrative: sanitised facts only
    gate = PrivacyGate()
    safe_payload = {
        "documents": [
            {
                "type": e["extraction"]["doc_type"] if e["extraction"] else "unknown",
                "outcome": e["outcome"]["label"],
                "version": e["version"],
            }
            for e in facts["entries"]
        ],
        "checks": [
            {"status": c["status"], "detail": gate.sanitize_text(c["detail"])}
            for c in facts["checks"]
        ],
        "missing": facts["missing_types"],
        "replacements": len(facts["replacements"]),
        "decided": bool(final),
    }
    text, meta = _ask(transport, allow_external, OFFICER_SYSTEM, safe_payload, owner=False)
    narrative = {
        "text": text or _officer_template(facts),
        **(meta if text else {"mode": meta["mode"], "note": meta.get("note")}),
    }
    inv = (facts["briefing"] or {}).get("investigator")
    officer_view = {
        "view": "officer",
        "application": {
            "id": app["id"],
            "business_name": app["business_name"],
            "journey_type": app["journey_type"],
            "entity_type": facts["entity_type"],
            "status": app["status"],
            "stage": facts["stage"].stage,
            "submitted_at": app["created_at"],
            "updated_at": app["updated_at"],
        },
        "assigned_officer": facts["officer"]
        and {
            "display_name": facts["officer_name"],
            "staff_level": facts["officer"]["staff_level"],
            "branch": facts["officer"]["branch"],
        },
        "documents": [
            {
                "document_id": e["doc"]["id"],
                "filename": e["doc"]["original_filename"],
                "type": e["extraction"]["doc_type"] if e["extraction"] else "unknown",
                "version": e["version"],
                "uploaded_at": e["doc"]["created_at"],
                "sha256": e["doc"]["sha256"],
                "check_outcome": for_staff(e["outcome"]),
                "verification": VERIFICATION_NOTE,
                "previous_versions": [
                    {
                        "version": i + 1,
                        "document_id": r["old_document_id"],
                        "filename": r["old_filename"],
                        "sha256": r["old_sha256"],
                        "uploaded_at": r["old_uploaded_at"],
                        "replaced_at": r["replaced_at"],
                    }
                    for i, r in enumerate(e["previous"])
                ],
            }
            for e in facts["entries"]
        ],
        "document_checks": facts["checks"],
        "reading_limitations": cf.reading_limits(facts),
        "verification": _verification_block(facts),
        "discrepancies": [c for c in facts["checks"] if c["status"] == "discrepancy_found"],
        "issues": {"unresolved": unresolved, "resolved": resolved},
        "replacement_history": [
            {
                "old_document_id": r["old_document_id"],
                "new_document_id": r["new_document_id"],
                "old_filename": r["old_filename"],
                "replaced_at": r["replaced_at"],
                "reason": r["reason"],
            }
            for r in facts["replacements"]
        ],
        "agent_recommendations": {
            "investigator": inv,
            "investigator_status": (facts["outcome"] or {}).get("status", "not_run"),
            "follow_up_questions": (facts["briefing"] or {}).get("follow_up_questions", []),
            "human_review_required": True,
        },
        "evidence_references": cf.evidence_refs(facts),
        "decision": final
        and {
            "outcome": final["decision"],
            "reason": final["reason"],
            "decided_by": final["officer"],
            "recorded_at": final["recorded_at"],
        },
        "decision_history": [
            {
                "outcome": d["decision"],
                "reason": d["reason"],
                "by": d["officer"],
                "at": d["recorded_at"],
            }
            for d in facts["decisions"]
        ],
        "narrative": narrative,
        "provenance": {
            "pipeline_version": PIPELINE_VERSION,
            "investigator_mode": ai["mode"] if ai else "not_run",
            "investigator_provider": ai["provider"] if ai else None,
            "investigator_model": ai["model"] if ai else None,
            "ai_pipeline_version": ai["pipeline_version"] if ai else None,
            "generated_at": now,
        },
        "note": "This report records findings. It does not approve or reject anyone.",
    }
    customer_view = {
        "view": "customer",
        "application": {
            "id": app["id"],
            "business_name": app["business_name"],
            "submitted_at": app["created_at"],
            "stage": facts["stage"].public(),
            "assigned_officer": facts["officer_name"],
        },
        "documents": [
            {
                "document_id": e["doc"]["id"],
                "filename": e["doc"]["original_filename"],
                "version": e["version"],
                "uploaded_at": e["doc"]["created_at"],
                "check_outcome": {k: e["outcome"][k] for k in ("code", "label", "detail")},
                "verification": VERIFICATION_NOTE,
                "needs_replacement": e["outcome"]["needs_replacement"] and not final,
            }
            for e in facts["entries"]
        ],
        "outstanding_requirements": requirements(facts),
        "replacement_history": [
            {"filename": r["old_filename"], "replaced_at": r["replaced_at"]}
            for r in facts["replacements"]
        ],
        "summary": owner_progress_summary(facts, transport, allow_external),
        "final_summary": final_summary(facts),
        "note": "Document checks show whether files were readable and consistent. They are not an "
        "official verification and not the bank's decision.",
        "generated_at": now,
    }
    return {
        "officer": officer_view,
        "customer": customer_view,
        "fingerprint": _fingerprint(facts),
        "status": "final" if final else "interim",
        "final_decision": final["decision"] if final else None,
        "narrative_mode": narrative["mode"],
        "provider": (ai or {}).get("provider"),
        "model": (ai or {}).get("model"),
    }


def persist(svc, app_id: str, rep: dict) -> dict:
    db = svc.db
    with db.tx(f"report:{app_id}"):
        cur = db.run("SELECT MAX(version) AS v FROM kyc_reports WHERE application_id=?", (app_id,))
        version = int(cur[0]["v"] or 0) + 1
        rid = opaque_id("rpt")
        rep["officer"]["report_id"] = rep["customer"]["report_id"] = rid
        rep["officer"]["version"] = rep["customer"]["version"] = version
        rep["officer"]["status"] = rep["customer"]["status"] = rep["status"]
        db.run(
            "INSERT INTO kyc_reports(id,application_id,version,status,fingerprint,officer_json,customer_json,final_decision,"
            "narrative_mode,provider,model,pipeline_version,created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                rid,
                app_id,
                version,
                rep["status"],
                rep["fingerprint"],
                json.dumps(rep["officer"]),
                json.dumps(rep["customer"]),
                rep["final_decision"],
                rep["narrative_mode"],
                rep["provider"],
                rep["model"],
                PIPELINE_VERSION,
                datetime.now(UTC).isoformat(),
            ),
        )
    return {"id": rid, "version": version, **{k: rep[k] for k in ("officer", "customer", "status")}}


def latest(svc, app_id: str) -> dict | None:
    rows = svc.db.run(
        "SELECT * FROM kyc_reports WHERE application_id=? ORDER BY version DESC LIMIT 1", (app_id,)
    )
    if not rows:
        return None
    r = dict(rows[0])
    return {
        "id": r["id"],
        "version": r["version"],
        "status": r["status"],
        "fingerprint": r["fingerprint"],
        "officer": json.loads(r["officer_json"]),
        "customer": json.loads(r["customer_json"]),
        "created_at": r["created_at"],
    }


def ensure(svc, queue, app_id: str, transport=None, allow_external=False, *, force=False) -> dict:
    """Return the current report, regenerating when the stored facts changed since the last one
    (a replaced document, a decision, new AI results, a correction)."""
    facts = cf.load(svc, queue, app_id)
    cur = latest(svc, app_id)
    if cur and not force and cur["fingerprint"] == _fingerprint(facts):
        return cur
    rep = build_report(svc, queue, app_id, transport, allow_external, facts)
    saved = persist(svc, app_id, rep)
    return latest(svc, app_id) or saved


def refresh_after_change(svc, app_id: str, transport=None, allow_external=False) -> None:
    """Called when a document is replaced or a case is decided. Never raises into the caller."""
    try:
        ensure(svc, svc.ai_queue, app_id, transport, allow_external)
    except Exception:  # noqa: BLE001 - a report problem must not break the upload or decision
        pass
