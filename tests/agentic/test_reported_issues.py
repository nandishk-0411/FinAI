"""One regression test per problem found in manual testing of the portals."""

from tests.agentic.test_backend_gaps import (
    INV_BAD,
    INV_GOOD,
    case_with_invoice,
    decide,
    officer_of,
    pdf,
    replace,
    workspace,
)
from tests.ai.agentic import decision_body, ready_case
from tests.ai.conftest import make_worker, upload


def overview(c, aid):
    r = c.get(f"/api/owner/applications/{aid}/overview", headers=c.owner)
    assert r.status_code == 200, r.text
    return r.json()


def test_invoice_is_named_and_not_left_as_being_identified(world):
    aid, inv = case_with_invoice(world, INV_GOOD)
    doc = next(d for d in overview(world, aid)["documents_detail"] if d["document_id"] == inv["id"])
    assert "invoice" in str(doc).lower().replace("invoice.pdf", "")
    assert "being identified" not in str(doc)


def test_replacing_one_file_does_not_read_the_others_again(world):
    aid, inv = case_with_invoice(world, INV_BAD)
    before = {j["document_id"]: j["id"] for j in world.queue.for_application(aid)}
    assert replace(world, aid, inv["id"], "invoice2.pdf", pdf(INV_GOOD)).status_code == 200
    new = [j for j in world.queue.for_application(aid) if j["id"] not in before.values()]
    assert len(new) == 1 and new[0]["document_id"] not in before


def test_the_same_rescan_request_clicked_twice_is_recorded_once(world):
    aid, _ = case_with_invoice(world, INV_BAD)
    h = officer_of(world, aid)
    body = {"decision": "REQUEST_RESCAN", "reason": "Please send a readable invoice."}
    url = f"/api/officer/applications/{aid}/decision"
    assert world.post(url, headers=h, json=body).status_code == 200
    assert world.post(url, headers=h, json=body).json()["duplicate"] is True
    n = world.svc.db.run("SELECT COUNT(*) AS n FROM decisions WHERE packet_id=?", (aid,))[0]["n"]
    assert n == 1


def test_the_same_decision_clicked_twice_is_recorded_once(world):
    aid, _ = case_with_invoice(world, INV_GOOD)
    h = officer_of(world, aid)
    body = decision_body(world, aid, h, "APPROVE", "Reviewed against the documents.")
    url = f"/api/officer/applications/{aid}/decision"
    first = world.post(url, headers=h, json=body)
    again = world.post(url, headers=h, json=body)
    assert first.status_code == 200, first.text
    assert again.status_code == 409 and "already been decided" in again.text
    n = world.svc.db.run("SELECT COUNT(*) AS n FROM decisions WHERE packet_id=?", (aid,))[0]["n"]
    assert n == 1
    assert (
        decide(world, aid, "ESCALATE_HARD_FAIL").status_code == 409
    )  # a different one is still refused


def test_a_decided_case_takes_no_more_files(world):
    aid, inv = case_with_invoice(world, INV_GOOD)
    assert decide(world, aid).status_code == 200
    r = replace(world, aid, inv["id"], "late.pdf", pdf(INV_BAD))
    assert r.status_code in (409, 422)
    r = world.post(
        f"/api/applications/{aid}/documents",
        headers=world.owner,
        files={"file": ("late.pdf", pdf(INV_BAD), "application/pdf")},
    )
    assert r.status_code in (409, 422)
    assert overview(world, aid)["final_summary"]["available"] is True


def test_business_type_is_asked_once_and_drives_the_missing_documents(world):
    r = world.post(
        "/api/applications",
        headers=world.owner,
        json={
            "business_name": "Test Traders",
            "journey_type": "full_onboarding",
            "entity_type": "partnership",
        },
    )
    assert r.status_code == 200, r.text
    assert world.svc.row(r.json()["id"])["entity_type"] == "partnership"
    bad = world.post(
        "/api/applications",
        headers=world.owner,
        json={
            "business_name": "Test Traders",
            "journey_type": "full_onboarding",
            "entity_type": "bank branch",
        },
    )
    assert bad.status_code == 422


def test_activity_does_not_repeat_the_same_line_for_one_file(world):
    aid, _ = case_with_invoice(world, INV_GOOD)
    last = {}
    for e in overview(world, aid)["timeline"]:
        assert last.get(e["document_id"]) != e["detail"]
        last[e["document_id"]] = e["detail"]


def test_officer_request_reaches_the_owner_with_the_file_and_the_reason(world):
    aid, inv = case_with_invoice(world, INV_BAD)
    h = officer_of(world, aid)
    url = f"/api/officer/cases/{aid}/documents/{inv['id']}/request-replacement"
    body = {"reason": "The total does not match quantity times rate."}
    assert world.post(url, headers=h, json=body).status_code == 200
    assert world.post(url, headers=h, json=body).json()["duplicate"] is True
    need = overview(world, aid)["outstanding"]
    mine = [o for o in need if o["document_id"] == inv["id"]]
    assert len(mine) == 1 and mine[0]["blocking"]
    asked = workspace(world, aid)["document_replacement_requests"]
    assert [(a["status"], a["reason"]) for a in asked] == [("pending", body["reason"])]
    assert replace(world, aid, inv["id"], "invoice2.pdf", pdf(INV_GOOD)).status_code == 200
    make_worker(world).drain()
    assert workspace(world, aid)["document_replacement_requests"][0]["status"] == "replaced"


def test_copilot_lists_what_is_still_not_verified(world):
    aid, *_ = ready_case(world)
    world.app.state.case_transport = None
    pending = [c for c in workspace_checks(world, aid) if c["status"] == "not_verified"]
    r = world.post(
        f"/api/officer/cases/{aid}/copilot",
        headers=world.officer,
        json={"message": "List the discrepancies"},
    ).json()
    assert pending and "Still not verified" in r["answer"]


def workspace_checks(c, aid):
    import json

    row = c.svc.db.run("SELECT checks_json FROM ai_case_results WHERE application_id=?", (aid,))
    return json.loads(row[0]["checks_json"])


def test_missing_documents_must_be_acknowledged_before_approval(world):
    """Found in the live run: the type chosen by the owner reached the checks but not the gate."""
    r = world.post(
        "/api/applications",
        headers=world.owner,
        json={
            "business_name": "Test Traders",
            "journey_type": "full_onboarding",
            "entity_type": "proprietorship",
        },
    )
    aid = r.json()["id"]
    upload(world, aid, "invoice.pdf", pdf(INV_GOOD))
    make_worker(world).drain()
    h = officer_of(world, aid)
    world.post(f"/api/applications/{aid}/analyze", headers=h)
    body = decision_body(world, aid, h, "APPROVE", "Reviewed against the documents.")
    assert any(c.startswith("document_completeness") for c in body["acknowledged"])
    url = f"/api/officer/applications/{aid}/decision"
    assert world.post(url, headers=h, json=body | {"acknowledged": []}).status_code == 409
    assert world.post(url, headers=h, json=body).status_code == 200
    seen = world.svc.db.run("SELECT action FROM audit_log WHERE action='decision.exception'")
    assert len(seen) == 1
