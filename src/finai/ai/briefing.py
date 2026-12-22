"""Officer briefing: assembled from stored facts. It summarises; it never decides.

Structure is deterministic, so every line traces to a document, check or finding. The optional
model only contributes follow-up questions (validated, sanitised aliases) and is labelled.
"""

from __future__ import annotations

from finai.ai import PIPELINE_VERSION
from finai.ai.checks import REQUIRED_DOCS, CheckResult
from finai.ai.investigator import Outcome
from finai.ai.wording import label

DECISION_WORDS = ("approve", "reject", "decline")


def build_briefing(
    *,
    application: dict,
    documents: list[dict],
    checks: list[CheckResult],
    outcome: Outcome | None,
    entity_type: str | None,
    corrections: list[dict],
    memory: list[dict],
) -> dict:
    types = [d["doc_type"] for d in documents if d["doc_type"] != "unknown"]
    required = REQUIRED_DOCS.get(entity_type or "", ())
    status_groups: dict[str, list[dict]] = {}
    for c in checks:
        status_groups.setdefault(c.status.value, []).append(
            {
                "id": c.id,
                "kind": c.kind,
                "detail": c.detail,
                "evidence": c.evidence_ids,
                "synthetic": c.synthetic,
            }
        )
    rep = outcome.report if outcome else None
    questions = []
    for c in checks:
        if c.kind == "document_completeness":
            continue  # asked below, one question per missing paper
        if c.status.value == "discrepancy_found":
            questions.append(f"Please explain: {c.detail}")
        elif c.status.value == "unable_to_read":
            questions.append(
                "Can you provide a clearer copy of the document that was hard to read?"
            )
    questions += [f"Can you provide your {label(t)}?" for t in required if t not in types]
    return {
        "business": {
            "name": application["business_name"],
            "journey": application["journey_type"],
            "entity_type": entity_type or "not provided",
        },
        "documents_received": [
            {"document_id": d["document_id"], "type": d["doc_type"], "status": d["status"]}
            for d in documents
        ],
        "completeness": {
            "required": list(required),
            "missing": [t for t in required if t not in types],
        },
        "verified_vs_unverified": status_groups,
        "investigator": None if rep is None else rep.model_dump(),
        "investigator_status": None if outcome is None else outcome.status,
        "discrepancies": [c.detail for c in checks if c.status.value == "discrepancy_found"],
        "missing_evidence": [label(t) for t in required if t not in types],
        "follow_up_questions": list(dict.fromkeys(questions))[:8],
        "officer_corrections": [
            {
                k: c[k]
                for k in ("field_name", "original_value", "corrected_value", "reason", "created_at")
            }
            for c in corrections
        ],
        "prior_visits": [m.get("text", "")[:200] for m in memory[:3]],
        "model": {
            "mode": outcome.mode if outcome else "rule_based",
            "provider": outcome.provider if outcome else "",
            "model": outcome.model if outcome else "",
        },
        "pipeline_version": PIPELINE_VERSION,
        "human_review_required": True,
        "note": "This briefing does not approve or reject anyone. A bank officer decides.",
    }
