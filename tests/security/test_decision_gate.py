"""APPROVE is decided on the current evidence: nothing stale, unread or unresolved gets through."""

from tests.agentic.conftest import world  # noqa: F401  (fixture)
from tests.ai import synth
from tests.ai.agentic import ready_case
from tests.ai.conftest import upload

from finai.audit import AuditLog

MISMATCH = [
    "Income Tax Department  Permanent Account Number Card",
    "PAN: ZZZZZ9999Z",
    "Name: Test Traders",
]
WHY = "Visited the premises and confirmed the business in person."


def view(c, aid):
    r = c.get(f"/api/officer/cases/{aid}/workspace", headers=c.officer)
    assert r.status_code == 200, r.text
    return r.json()["approval"]


def approve(c, aid, **body):
    body = {"decision": "APPROVE", "reason": WHY} | body
    return c.post(f"/api/officer/applications/{aid}/decision", headers=c.officer, json=body)


def everything(a):
    return {
        "evidence_version": a["evidence_version"],
        "acknowledged": [b["code"] for b in a["blockers"]],
    }


def actions(c):
    return [e["action"] for e in AuditLog(c.svc.db).entries()]


def test_reported_bypass_a_gstin_pan_mismatch_cannot_be_approved_even_with_every_box_ticked(world):  # noqa: F811
    aid, *_ = ready_case(world, pan_lines=MISMATCH)
    a = view(world, aid)
    assert not a["can_approve"]
    r = approve(world, aid, **everything(a))
    assert r.status_code == 409, r.text
    assert world.svc.row(aid)["status"] != "decided" and "decision.blocked" in actions(world)


def test_the_mismatch_still_blocks_when_stored_results_are_stale_or_gone(world):  # noqa: F811
    aid, *_ = ready_case(world, pan_lines=MISMATCH)
    for sql in (
        "UPDATE ai_case_results SET status='stale_replaced'",
        "DELETE FROM ai_case_results",
    ):
        world.svc.db.run(sql)
        a = view(world, aid)
        assert not a["can_approve"], sql
        assert approve(world, aid, **everything(a)).status_code == 409, sql


def test_evidence_that_changed_after_the_officer_looked_is_refused(world):  # noqa: F811
    aid, *_ = ready_case(world)
    seen = view(world, aid)
    upload(
        world,
        aid,
        "bank.pdf",
        synth.digital_pdf([["Bank Statement", "Account Holder: Test Traders"]]),
    )
    r = approve(world, aid, **everything(seen))
    assert r.status_code == 409 and ("changed" in r.text or "read" in r.text), r.text


def test_approval_without_an_evidence_version_is_refused(world):  # noqa: F811
    aid, *_ = ready_case(world)
    assert approve(world, aid).status_code == 409


def test_unprocessed_documents_block_approval(world):  # noqa: F811
    aid, *_ = ready_case(world, process=False)
    a = view(world, aid)
    assert not a["can_approve"] and any(b["code"].startswith("processing:") for b in a["blockers"])
    assert approve(world, aid, **everything(a)).status_code == 409


def test_open_findings_need_each_acknowledgement_and_a_justification_and_are_audited(world):  # noqa: F811
    aid, *_ = ready_case(world)  # a proprietorship without its bank statement
    a = view(world, aid)
    codes = [b["code"] for b in a["blockers"]]
    assert a["can_approve"] and a["needs_justification"] and codes, a
    v = a["evidence_version"]
    assert approve(world, aid, evidence_version=v).status_code == 409
    assert (
        approve(
            world, aid, evidence_version=v, acknowledged=codes, reason="looks ok now"
        ).status_code
        == 409
    )
    r = approve(world, aid, evidence_version=v, acknowledged=codes)
    assert r.status_code == 200, r.text
    entry = next(e for e in AuditLog(world.svc.db).entries() if e["action"] == "decision.exception")
    assert "document_completeness:1" in str(entry) and AuditLog(world.svc.db).verify()["ok"]
    assert approve(world, aid, **everything(a)).status_code == 409  # already decided


def test_escalating_or_asking_for_more_is_never_blocked_by_findings(world):  # noqa: F811
    aid, *_ = ready_case(world, pan_lines=MISMATCH)
    r = approve(world, aid, decision="ESCALATE_HARD_FAIL")
    assert r.status_code == 200, r.text
