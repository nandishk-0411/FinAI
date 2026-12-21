"""Backend gaps reported by the frontend: stale smart check after replacement, officer-requested
replacement, workspace decision reason, reading status, assignment policy."""

from tests.agentic.conftest import make_worker, synth, uid, uploaded_case
from tests.ai.conftest import upload

INV_BAD = ["Tax Invoice", "Quantity: 10", "Rate: 100", "Total: 1500"]
INV_GOOD = ["Tax Invoice", "Quantity: 10", "Rate: 100", "Total: 1000"]


def pdf(lines):
    return synth.digital_pdf([lines])


def officer_of(c, aid):
    """Headers of the officer the case was auto-assigned to."""
    return c.officer if c.svc.row(aid)["assigned_officer_id"] == uid(c, "off@example.com") else c.officer2


def decide(c, aid, decision="APPROVE"):
    return c.post(
        f"/api/officer/applications/{aid}/decision",
        headers=officer_of(c, aid),
        json={"decision": decision, "reason": "Reviewed against the documents."},
    )


def replace(c, aid, doc_id, name, data):
    return c.post(
        f"/api/applications/{aid}/documents/{doc_id}/replace",
        headers=c.owner,
        files={"file": (name, data, "application/pdf")},
    )


def case_with_invoice(c, lines):
    aid, _, _ = uploaded_case(c)
    inv = upload(c, aid, "invoice.pdf", pdf(lines))
    make_worker(c).drain()
    r = c.post(f"/api/applications/{aid}/analyze", headers=officer_of(c, aid))
    assert r.status_code == 200, r.text
    return aid, inv


def test_replacement_refreshes_the_decision_gate_without_manual_analyze(world):
    aid, inv = case_with_invoice(world, INV_BAD)
    assert world.sup.run_row(aid)  # supervisor ran
    assert world.svc.run_row(aid)["smart"]["overall"] == "HARD_FAIL"
    assert decide(world, aid).status_code == 409
    r = replace(world, aid, inv["id"], "invoice2.pdf", pdf(INV_GOOD))
    assert r.status_code == 200, r.text
    make_worker(world).drain()
    assert world.svc.run_row(aid)["smart"]["overall"] != "HARD_FAIL"
    assert decide(world, aid).status_code == 200


def test_still_failing_replacement_keeps_blocking(world):
    aid, inv = case_with_invoice(world, INV_BAD)
    bad2 = ["Tax Invoice", "Quantity: 10", "Rate: 100", "Total: 1600"]
    assert replace(world, aid, inv["id"], "invoice2.pdf", pdf(bad2)).status_code == 200
    make_worker(world).drain()
    assert world.svc.run_row(aid)["smart"]["overall"] == "HARD_FAIL"
    assert decide(world, aid).status_code == 409
