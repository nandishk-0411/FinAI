"""Case stage and document wording, derived from stored records only. Pure functions, no I/O.

The owner-facing stage is never a guess or a timer: it is computed from processing jobs, document
stages, the latest decision and whether the AI case result exists. A document CHECK outcome
("Readable and consistent") is deliberately a different thing from the final KYC decision and
from verification against an official source, which this build never performs.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

STAGES = (
    "Received",
    "Queued",
    "Reading",
    "Checking",
    "Investigation",
    "Additional Documents Required",
    "Officer Review",
    "Completed",
)
SLUGS = {s: re.sub(r"[^a-z]+", "_", s.lower()).strip("_") for s in STAGES}

# job stage -> rank of the owner stage. Worker checkpoint order is reading, smart_checking,
# privacy_check, investigation, case_preparation; the owner only sees five plain steps.
_JOB_RANK = {
    "queued": 1,
    "reading": 2,
    "smart_checking": 3,
    "privacy_check": 3,
    "investigation": 4,
    "case_preparation": 4,
    "officer_review": 6,
}
_RANK_STAGE = {1: "Queued", 2: "Reading", 3: "Checking", 4: "Investigation", 6: "Officer Review"}
# document-level stages written by ApplicationService._stage (used when no job exists)
_DOC_RANK = {
    "saved": 0,
    "queued": 1,
    "reading": 2,
    "checking": 3,
    "ready_for_officer": 6,
    "needs_attention": 6,
}

OWNER_ACTIONABLE_FAILURES = frozenset(
    {"password_protected", "corrupt", "rejected", "unsupported", "unreadable"}
)
UNREADABLE_STATUSES = frozenset(
    {"unreadable", "password_protected", "corrupt", "unsupported", "rejected"}
)
CLOSING_DECISIONS = frozenset({"APPROVE"})
ESCALATE = "ESCALATE_HARD_FAIL"  # stays open: a manager has to hand it back, see `escalation`
ESCALATED_TEXT = "Your application was passed to a manager for further review."

STAGE_TEXT = {
    "Received": "We have your application and files. Reading has not started yet.",
    "Queued": "Your files are waiting in line to be read.",
    "Reading": "We are reading your files.",
    "Checking": "We are checking what was read for completeness and consistency.",
    "Investigation": "Your file is being looked at in more detail before it goes to a person.",
    "Additional Documents Required": "We need one or more documents from you to go further.",
    "Officer Review": "A KYC Officer is reviewing your application.",
    "Completed": "The bank has recorded a decision on your application.",
}


@dataclass
class StageResult:
    stage: str
    reason: str  # which stored record decided it (for tests and the officer view)
    index: int = 0
    slug: str = ""
    message: str = ""
    blocking_documents: list[str] = field(default_factory=list)

    def public(self) -> dict:
        return {
            "stage": self.stage,
            "slug": self.slug,
            "index": self.index,
            "of": len(STAGES),
            "message": self.message,
        }


def escalation(db, app_id: str) -> dict | None:
    """The escalation that still waits for a manager, or None. A manager ends it by giving the case
    to an officer, the same one or another, with a reason."""
    rows = db.run(
        "SELECT d.*, a.status AS app_status FROM decisions d JOIN applications a ON a.id=d.packet_id "
        "WHERE d.packet_id=? ORDER BY d.seq DESC LIMIT 1",
        (app_id,),
    )
    if not rows or rows[0]["decision"] != ESCALATE or rows[0]["app_status"] == "decided":
        return None
    handed_back = db.run(
        "SELECT 1 AS x FROM assignment_events WHERE application_id=? AND kind='override' "
        "AND new_officer_id IS NOT NULL AND reason<>'legacy manual assignment' AND created_at>?",
        (app_id, rows[0]["recorded_at"]),
    )
    return None if handed_back else dict(rows[0])


def _result(stage: str, reason: str, blocking: list[str] | None = None) -> StageResult:
    return StageResult(
        stage,
        reason,
        STAGES.index(stage) + 1,
        SLUGS[stage],
        STAGE_TEXT[stage],
        blocking or [],
    )


def derive_stage(
    *,
    app_status: str,
    decision: str | None,
    decision_at: str | None,
    docs: list[dict],
    jobs: list[dict],
    extraction_status: dict[str, str] | None = None,
    requested_docs: frozenset[str] | set[str] | None = None,
    escalated: bool = False,
) -> StageResult:
    """docs: {id, stage, created_at}; jobs: {document_id, status, stage, attempts, failure_code};
    extraction_status: document id -> ReadStatus value of the current extraction;
    requested_docs: ids of current documents the assigned officer asked the owner to replace."""
    ext = extraction_status or {}
    # 1. a recorded final decision closes the case. A rescan request or an escalation does not.
    if decision in CLOSING_DECISIONS or (app_status == "decided" and decision != "REQUEST_RESCAN"):
        return _result("Completed", "decision")
    if escalated:
        r = _result("Officer Review", "escalated")
        r.message = ESCALATED_TEXT
        return r
    if decision == "REQUEST_RESCAN" and decision_at:
        answered = any((d.get("created_at") or "") > decision_at for d in docs)
        if not answered:
            return _result("Additional Documents Required", "rescan_requested")
    if not docs:
        return _result("Received", "no_documents")

    doc_ids = {d["id"] for d in docs}
    jobs = [j for j in jobs if j["document_id"] in doc_ids]  # jobs of replaced files are history
    jobs_by_doc: dict[str, list[dict]] = {}
    for j in jobs:
        jobs_by_doc.setdefault(j["document_id"], []).append(j)

    # 2. a document the owner must replace
    blocking: list[str] = []
    for d in docs:
        js = jobs_by_doc.get(d["id"], [])
        latest = js[-1] if js else None
        failed_hard = d.get("stage") == "read_failed" or ext.get(d["id"]) in UNREADABLE_STATUSES
        job_hard = bool(
            latest
            and latest["status"] in ("needs_human", "failed")
            and (latest.get("failure_code") or "") in OWNER_ACTIONABLE_FAILURES
        )
        if failed_hard or job_hard:
            blocking.append(d["id"])
    if blocking:
        return _result("Additional Documents Required", "unreadable_document", blocking)
    asked = [d["id"] for d in docs if d["id"] in (requested_docs or ())]
    if asked:
        return _result("Additional Documents Required", "replacement_requested", asked)

    # 3. work still in flight: the least advanced active job decides
    active = [j for j in jobs if j["status"] in ("queued", "running")]
    if active:
        ranks = []
        for j in active:
            rank = _JOB_RANK.get(j.get("stage") or "queued", 1)
            if j["status"] == "running" and rank == 1:
                rank = 2  # claimed, so reading has begun
            ranks.append(rank)
        return _result(_RANK_STAGE[min(ranks)], "active_job")

    # 4. no job rows (pipeline off, legacy analyse): fall back to the document stages
    doc_ranks = [_DOC_RANK.get(d.get("stage") or "saved", 0) for d in docs]
    low = min(doc_ranks)
    if low == 0:
        return _result("Received", "documents_saved")
    if low in (1, 2, 3):
        return _result(_RANK_STAGE[low], "document_stage")
    return _result("Officer Review", "all_documents_read")


# ---- document wording ---------------------------------------------------------------------
VERIFICATION_NOTE = "Not yet verified against an official source."


def document_outcome(
    *,
    stage: str,
    extraction_status: str | None,
    has_discrepancy: bool = False,
    job_status: str | None = None,
    failure_code: str | None = None,
    requested_reason: str | None = None,
    cross_checked: bool = True,
    unclassified: bool = False,
    earlier_check: bool = False,
) -> dict:
    """The outcome of the DOCUMENT CHECK only. It is not a KYC decision and never says verified.
    `requested_reason`: the owner-safe reason when the assigned officer asked for a replacement."""
    base = {"verification": VERIFICATION_NOTE, "needs_replacement": False}
    if requested_reason and stage not in ("saved", "queued", "reading", "checking"):
        return base | {
            "code": "replacement_requested",
            "label": "Replacement requested",
            "detail": f"Your KYC Officer asked for a replacement: {requested_reason}",
            "needs_replacement": True,
        }
    if (
        stage == "read_failed"
        or extraction_status in UNREADABLE_STATUSES
        or (failure_code or "") in OWNER_ACTIONABLE_FAILURES
    ):
        return base | {
            "code": "replace_required",
            "label": "Needs a clearer copy",
            "detail": "We could not read this file. Please upload a clearer or unlocked copy.",
            "needs_replacement": True,
        }
    if unclassified:  # it reads fine; we just cannot tell what it is, and a new copy would not help
        return base | {
            "code": "team_review",
            "label": "With the bank team for review",
            "detail": "The bank team will check what kind of document this is.",
        }
    if stage == "needs_attention" or extraction_status == "needs_review":
        return base | {
            "code": "clearer_copy",
            "label": "Needs a clearer copy",
            "detail": "Part of this file was hard to read. A clearer copy may help.",
            "needs_replacement": True,
        }
    if stage in ("saved", "queued") or job_status == "queued":
        return base | {
            "code": "waiting",
            "label": "Waiting to be read",
            "detail": "This file is saved and waiting in line.",
        }
    if stage in ("reading", "checking") or job_status == "running":
        return base | {
            "code": "reading",
            "label": "Being read and checked",
            "detail": "We are reading this file now.",
        }
    if earlier_check:  # finished by the old check; the document reader has never opened it
        return base | {
            "code": "waiting",
            "label": "Not read by the document reader yet",
            "detail": "This file went through an earlier, simpler check only.",
        }
    if has_discrepancy:
        return base | {
            "code": "team_review",
            "label": "With the bank team for review",
            "detail": "The bank team will look at this file alongside the others.",
        }
    if not cross_checked:  # "consistent" is a claim about the other documents: not made yet
        return base | {
            "code": "comparing",
            "label": "Read. Comparing with your other documents",
            "detail": "This file was not read again. It is being compared with your other documents.",
        }
    return base | {
        "code": "readable_consistent",
        "label": "Readable and consistent",
        "detail": "The file could be read and looks consistent with your other documents.",
    }


def for_staff(outcome: dict) -> dict:
    """The same outcome as an officer reads it: these sentences are written to the owner."""

    def say(t: str) -> str:
        t = t.replace("Your KYC Officer asked", "A KYC Officer asked")
        return t.replace("your other documents", "the other documents")

    return {
        "code": outcome["code"],
        "label": say(outcome["label"]),
        "detail": say(outcome["detail"]),
    }


def progress(stage: str) -> int:
    """Rough 0..100 position for a progress bar; Additional Documents Required holds its place."""
    return {
        "Received": 10,
        "Queued": 20,
        "Reading": 35,
        "Checking": 55,
        "Investigation": 70,
        "Additional Documents Required": 45,
        "Officer Review": 85,
        "Completed": 100,
    }[stage]


def officer_display_name(full_name: str | None) -> str:
    """Professional name for customers: initial and surname only, no email or id."""
    parts = [p for p in re.split(r"\s+", re.sub(r"[^A-Za-z .'-]", " ", full_name or "")) if p]
    # "Demo Officer" is a name plus the role: the role is said once, in front
    parts = [p for p in parts if p.lower() not in ("officer", "kyc", "credit")]
    if not parts:
        return "Your KYC Officer"
    if len(parts) == 1:
        return f"Officer {parts[0].title()}"
    return f"Officer {parts[0][0].upper()}. {parts[-1].title()}"
