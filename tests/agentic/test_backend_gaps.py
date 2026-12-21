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


def workspace(c, aid):
    r = c.get(f"/api/officer/cases/{aid}/workspace", headers=officer_of(c, aid))
    assert r.status_code == 200, r.text
    return r.json()


def test_workspace_decision_carries_the_recorded_reason_for_officers_only(world):
    aid, _, _ = uploaded_case(world)
    make_worker(world).drain()
    assert workspace(world, aid)["decision"] is None
    reason = "Reviewed against the documents; internal note ZEBRA-77."
    r = world.post(
        f"/api/officer/applications/{aid}/decision",
        headers=officer_of(world, aid),
        json={"decision": "APPROVE", "reason": reason},
    )
    assert r.status_code == 200, r.text
    d = workspace(world, aid)["decision"]
    assert set(d) == {"outcome", "at", "by", "reason"}
    assert d["outcome"] == "APPROVE" and d["reason"] == reason
    for path in ("overview", "summary", "report"):
        t = world.get(f"/api/owner/applications/{aid}/{path}", headers=world.owner).text
        assert "ZEBRA-77" not in t, path


def test_unread_document_has_explicit_reading_state_and_keeps_status_null(world):
    aid, _, _ = uploaded_case(world)  # queued, worker has not run
    world.svc.db.run(
        "UPDATE applications SET assigned_officer_id=? WHERE id=?", (uid(world, "off@example.com"), aid)
    )
    docs = workspace(world, aid)["documents"]
    assert docs and all(d["reading"]["status"] is None for d in docs)
    assert all(d["reading"]["state"] == "not_read" for d in docs)
    make_worker(world).drain()
    docs = workspace(world, aid)["documents"]
    assert all(d["reading"]["state"] == d["reading"]["status"] for d in docs)
    assert all(d["reading"]["state"] != "not_read" for d in docs)


def test_job_ids_never_look_like_phone_numbers_to_the_output_gate(world, monkeypatch):
    import types
    import uuid as real_uuid

    from finai.ai import jobs as jobs_mod
    from finai.gates import output_gate

    n = iter(range(100))
    fake = types.SimpleNamespace(
        uuid4=lambda: real_uuid.UUID(hex=f"a9876543210a98{next(n):02d}" + "3210987654321098")
    )
    monkeypatch.setattr(jobs_mod, "uuid", fake)
    aid, _, _ = uploaded_case(world)
    ids = [j["id"] for j in world.queue.for_application(aid)]
    assert len(ids) == 2
    assert [j["id"] for j in output_gate({"jobs": [{"id": i} for i in ids]})["jobs"]] == ids
