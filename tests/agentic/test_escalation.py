"""An escalated case goes to a manager and comes back to an officer: it is never closed or lost."""

from tests.agentic.conftest import uid
from tests.agentic.test_reported_issues import (
    INV_BAD,
    INV_GOOD,
    case_with_invoice,
    officer_of,
    overview,
)
from tests.agentic.test_visits import second_visit
from tests.ai.agentic import decision_body

WHY = "The total is wrong and the owner cannot explain it."
NOTE = "Ask the owner for a new invoice, then decide."


def decide(world, aid, choice="APPROVE", reason="Reviewed against the documents."):
    h = officer_of(world, aid)
    return world.post(
        f"/api/officer/applications/{aid}/decision",
        headers=h,
        json=decision_body(world, aid, h, choice, reason),
    )


def manager_sees(world, aid):
    o = world.get("/api/manager/ops/overview", headers=world.manager).json()
    return o, [
        e for e in o["exceptions"] if e["type"] == "case_escalated" and e["application_id"] == aid
    ]


def give_back(world, aid, officer, reason=NOTE):
    return world.post(
        f"/api/manager/ops/applications/{aid}/reassign",
        headers=world.manager,
        json={"officer_id": officer, "reason": reason},
    )


def bell(world, who):
    r = world.get("/api/notifications", headers=who).json()
    return str(r)


def test_an_escalated_case_waits_for_a_manager_and_comes_back(world):
    aid, _ = case_with_invoice(world, INV_BAD)
    h, me = officer_of(world, aid), world.svc.row(aid)["assigned_officer_id"]
    assert decide(world, aid, "ESCALATE_HARD_FAIL", WHY).status_code == 200

    # it is open, nobody calls it finished, and the manager sees why
    o, seen = manager_sees(world, aid)
    assert o["cases"]["completed"] == 0 and len(seen) == 1
    assert "total is wrong" in seen[0]["code"] and seen[0]["by"]
    assert aid in bell(world, world.manager) and "escalated" in bell(world, world.manager)
    ow = overview(world, aid)
    assert ow["stage"] == "Officer Review" and "passed to a manager" in str(ow)
    assert not ow["final_summary"]["available"]

    # until the manager acts the officer cannot decide it
    r = decide(world, aid, "REQUEST_RESCAN", "I want to see a better copy of it.")
    assert r.status_code == 409 and "manager" in r.text

    # only a manager can give it back, and only with a note; the same officer may have it
    url = f"/api/manager/ops/applications/{aid}/reassign"
    assert world.post(url, headers=h, json={"officer_id": me, "reason": NOTE}).status_code == 403
    assert give_back(world, aid, me, "short").status_code == 422
    assert give_back(world, aid, me).status_code == 200
    assert manager_sees(world, aid)[1] == []
    assert "new invoice" in bell(world, h)
    assert give_back(world, aid, me).status_code == 409  # nothing to give back any more

    # and the work goes on: more documents, or a second escalation
    assert (
        decide(world, aid, "REQUEST_RESCAN", "Please send a corrected invoice.").status_code == 200
    )
    assert decide(world, aid, "ESCALATE_HARD_FAIL", WHY + " Again.").status_code == 200
    assert len(manager_sees(world, aid)[1]) == 1


def test_the_manager_can_choose_another_officer_who_then_decides(world):
    aid, _ = case_with_invoice(world, INV_GOOD)
    first = world.svc.row(aid)["assigned_officer_id"]
    both = [uid(world, "off@example.com"), uid(world, "off2@example.com")]
    other = next(x for x in both if x != first)
    assert decide(world, aid, "ESCALATE_HARD_FAIL", WHY).status_code == 200
    assert give_back(world, aid, other).status_code == 200
    assert decide(world, aid).status_code == 200
    assert world.svc.row(aid)["status"] == "decided"
    # the visit is remembered with its last outcome
    past = world.svc.db.run(
        "SELECT sanitized_content AS c FROM case_memory_chunks WHERE application_id=? "
        "AND source_type='case_outcome'",
        (aid,),
    )
    assert len(past) == 1 and "Approved" in past[0]["c"]


def test_an_escalated_case_does_not_stop_other_cases(world):
    aid, _ = case_with_invoice(world, INV_BAD)
    assert decide(world, aid, "ESCALATE_HARD_FAIL", WHY).status_code == 200
    second = second_visit(world, INV_GOOD)
    assert world.svc.row(second)["assigned_officer_id"]


def test_the_owner_reads_what_the_officer_asked_for(world):
    aid, _ = case_with_invoice(world, INV_GOOD)
    want = "Please send the last three months of bank statements."
    assert decide(world, aid, "REQUEST_RESCAN", want).status_code == 200
    assert want in str(overview(world, aid)["outstanding"]) and want in bell(world, world.owner)
    # words an owner must not be sent are held back, and the request still arrives
    assert (
        decide(world, aid, "REQUEST_RESCAN", "Call 9876543210, risk score low.").status_code == 200
    )
    said = str(overview(world, aid)["outstanding"]) + bell(world, world.owner)
    assert "9876543210" not in said and "risk score" not in said
    assert "clearer or additional documents" in said
