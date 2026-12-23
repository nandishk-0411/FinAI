"""Pure stage derivation: no database, no model. Every status is produced by stored records."""

from finai.ai.case_status import (
    STAGES,
    derive_stage,
    document_outcome,
    officer_display_name,
)


def doc(i="d1", stage="saved", at="2026-01-01T00:00:00+00:00"):
    return {"id": i, "stage": stage, "created_at": at}


def job(i="d1", status="queued", stage="queued", attempts=0, code=None):
    return {
        "document_id": i,
        "status": status,
        "stage": stage,
        "attempts": attempts,
        "failure_code": code,
    }


def stage(**kw):
    base = dict(app_status="draft", decision=None, decision_at=None, docs=[doc()], jobs=[])
    return derive_stage(**{**base, **kw}).stage


def test_received_without_documents_or_jobs():
    assert stage(docs=[]) == "Received"
    assert stage() == "Received"  # saved, never queued


def test_queued_reading_checking_investigation_follow_the_job():
    assert stage(jobs=[job()]) == "Queued"
    assert stage(jobs=[job(status="running", stage="reading")]) == "Reading"
    assert stage(jobs=[job(status="running", stage="smart_checking")]) == "Checking"
    assert stage(jobs=[job(status="running", stage="privacy_check")]) == "Checking"
    assert stage(jobs=[job(status="running", stage="investigation")]) == "Investigation"
    assert stage(jobs=[job(status="running", stage="case_preparation")]) == "Investigation"


def test_least_advanced_active_job_wins():
    d = [doc("a"), doc("b")]
    j = [job("a", "running", "investigation"), job("b", "queued")]
    assert stage(docs=d, jobs=j) == "Queued"


def test_additional_documents_required():
    assert stage(docs=[doc(stage="read_failed")]) == "Additional Documents Required"
    assert (
        stage(jobs=[job(status="needs_human", code="corrupt")]) == "Additional Documents Required"
    )
    assert (
        stage(docs=[doc(stage="needs_attention")], extraction_status={"d1": "unreadable"})
        == "Additional Documents Required"
    )
    assert (
        stage(decision="REQUEST_RESCAN", decision_at="2026-02-01T00:00:00+00:00")
        == "Additional Documents Required"
    )


def test_internal_failure_is_not_an_owner_action():
    assert (
        stage(
            docs=[doc(stage="needs_attention")],
            jobs=[job(status="needs_human", code="privacy_blocked")],
        )
        == "Officer Review"
    )


def test_rescan_answered_by_a_newer_document_resumes_processing():
    s = stage(
        decision="REQUEST_RESCAN",
        decision_at="2026-02-01T00:00:00+00:00",
        docs=[doc(at="2026-02-02T00:00:00+00:00")],
        jobs=[job()],
    )
    assert s == "Queued"


def test_officer_review_when_all_work_is_done():
    assert (
        stage(
            jobs=[job(status="succeeded", stage="officer_review")],
            docs=[doc(stage="ready_for_officer")],
        )
        == "Officer Review"
    )
    assert stage(docs=[doc(stage="ready_for_officer")]) == "Officer Review"  # legacy analyse path


def test_completed_only_on_a_closing_decision():
    assert stage(decision="APPROVE", decision_at="x", app_status="decided") == "Completed"
    # an escalated case stays open until a manager gives it back to an officer
    e = dict(decision="ESCALATE_HARD_FAIL", decision_at="x")
    assert stage(**e, escalated=True) == "Officer Review"
    assert stage(**e, docs=[doc(stage="ready_for_officer")]) == "Officer Review"


def test_jobs_of_replaced_documents_are_history():
    j = [job("old", "queued"), job("d1", "succeeded", "officer_review")]
    assert stage(jobs=j, docs=[doc(stage="ready_for_officer")]) == "Officer Review"


def test_all_eight_statuses_are_reachable():
    seen = {
        stage(docs=[]),
        stage(jobs=[job()]),
        stage(jobs=[job(status="running", stage="reading")]),
        stage(jobs=[job(status="running", stage="smart_checking")]),
        stage(jobs=[job(status="running", stage="investigation")]),
        stage(docs=[doc(stage="read_failed")]),
        stage(docs=[doc(stage="ready_for_officer")]),
        stage(decision="APPROVE", decision_at="x"),
    }
    assert seen == set(STAGES)


def test_document_outcome_never_claims_official_verification():
    cases = [
        dict(stage="ready_for_officer", extraction_status="ok"),
        dict(stage="ready_for_officer", extraction_status="ok", has_discrepancy=True),
        dict(stage="needs_attention", extraction_status="needs_review"),
        dict(stage="read_failed", extraction_status="corrupt"),
        dict(stage="queued", extraction_status=None),
        dict(stage="reading", extraction_status=None),
    ]
    codes = set()
    for c in cases:
        o = document_outcome(**c)
        codes.add(o["code"])
        assert "verified" not in (o["label"] + o["detail"]).lower()
        assert o["verification"] == "Not yet verified against an official source."
    assert (
        document_outcome(stage="ready_for_officer", extraction_status="ok")["label"]
        == "Readable and consistent"
    )
    assert len(codes) >= 5


def test_officer_display_name():
    assert officer_display_name("Anita Sharma") == "Officer A. Sharma"
    assert officer_display_name("anita") == "Officer Anita"
    assert officer_display_name("") == "Your KYC Officer"
    assert "@" not in officer_display_name("x@y.com Rao")
