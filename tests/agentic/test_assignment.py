import threading

import pytest
from tests.agentic.conftest import FakeModel, make_worker, uid, uploaded_case
from tests.ai.conftest import new_case

from finai.ai.assignment import AssignmentService


def mk_case(world, name="Case"):
    return new_case(world, name=name)


def assigned_to(world, aid):
    return world.svc.row(aid)["assigned_officer_id"]


def test_least_loaded_officer_wins_ties_go_to_longest_unassigned(world):
    o1, o2 = uid(world, "off@example.com"), uid(world, "off2@example.com")
    a1, a2, a3 = (mk_case(world, f"C{i}") for i in range(3))
    assert world.asg.assign(a1)["state"] == "assigned"
    first = assigned_to(world, a1)
    assert world.asg.assign(a2)["officer_id"] != first  # the other officer has less load
    assert world.asg.assign(a3)["state"] == "assigned"
    loads = {o: world.asg.load_of(o)["open"] for o in (o1, o2)}
    assert sorted(loads.values()) == [1, 2]
    assert {e["mode"] for e in world.asg.history(a1)} == {
        "sample"
    }  # sample AI mode, no model asked


def test_concurrent_assignment_of_one_case_never_double_assigns(world):
    aid = mk_case(world)
    results, errors = [], []

    def go():
        try:
            results.append(world.asg.assign(aid))
        except Exception as e:  # noqa: BLE001
            errors.append(e)

    ts = [threading.Thread(target=go) for _ in range(12)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert not errors
    winners = [r for r in results if not r.get("already")]
    assert len(winners) == 1
    assert {r["officer_id"] for r in results} == {assigned_to(world, aid)}
    ev = world.svc.db.run(
        "SELECT COUNT(*) AS n FROM assignment_events WHERE application_id=? AND kind='auto'", (aid,)
    )
    assert ev[0]["n"] == 1


def test_concurrent_cases_respect_officer_capacity(world):
    for e in ("off@example.com", "off2@example.com"):
        world.asg.upsert_profile(uid(world, e), "available", 3)
    ids = [mk_case(world, f"Cap{i}") for i in range(10)]
    threads = [threading.Thread(target=world.asg.assign, args=(i,)) for i in ids]
    [t.start() for t in threads]
    [t.join() for t in threads]
    for e in ("off@example.com", "off2@example.com"):
        assert world.asg.load_of(uid(world, e))["open"] <= 3
    pending = world.svc.db.run(
        "SELECT COUNT(*) AS n FROM case_assignments WHERE state='pending_assignment'"
    )
    assert pending[0]["n"] == 4  # 10 cases, 6 slots
    assert sum(1 for i in ids if assigned_to(world, i)) == 6


def test_no_eligible_officer_goes_pending_then_is_retried_when_capacity_appears(world):
    for e in ("off@example.com", "off2@example.com"):
        world.asg.upsert_profile(uid(world, e), "away")
    aid = mk_case(world)
    res = world.asg.assign(aid)
    assert res["state"] == "pending_assignment" and not assigned_to(world, aid)
    assert world.asg.retry_pending() == 0  # still nobody
    # manager marks an officer available through the API: pending cases are retried at once
    r = world.patch(
        f"/api/manager/ops/officers/{uid(world, 'off2@example.com')}/availability",
        headers=world.manager,
        json={"availability": "available"},
    )
    assert r.status_code == 200, r.text
    assert assigned_to(world, aid) == uid(world, "off2@example.com")
    kinds = [e["kind"] for e in world.asg.history(aid)]
    assert kinds == ["pending", "auto"]


def test_inactive_and_restricted_officers_are_not_assigned(world):
    world.svc.db.run("UPDATE users SET is_active=0 WHERE email='off@example.com'")
    world.svc.db.run("UPDATE users SET staff_level='auditor' WHERE email='off2@example.com'")
    aid = mk_case(world)
    assert world.asg.assign(aid)["state"] == "pending_assignment"


def test_supervisor_flow_assigns_pending_case_when_officer_returns(world):
    for e in ("off@example.com", "off2@example.com"):
        world.asg.upsert_profile(uid(world, e), "busy")
    aid, *_ = uploaded_case(world)
    make_worker(world).drain()
    assert world.sup.run_row(aid)["status"] == "waiting"
    assert (
        world.svc.db.run("SELECT state FROM case_assignments")[0]["state"] == "pending_assignment"
    )
    world.asg.upsert_profile(uid(world, "off@example.com"), "available")
    make_worker(world).drain()  # the worker loop retries pending assignments and resumes the run
    assert assigned_to(world, aid) == uid(world, "off@example.com")
    assert world.sup.run_row(aid)["status"] == "completed"


def test_manager_override_needs_reason_keeps_history_and_is_audited(world):
    aid = mk_case(world)
    world.asg.assign(aid)
    first = assigned_to(world, aid)
    other = (
        uid(world, "off2@example.com")
        if first == uid(world, "off@example.com")
        else uid(world, "off@example.com")
    )
    url = f"/api/manager/ops/applications/{aid}/reassign"
    assert (
        world.post(
            url, headers=world.manager, json={"officer_id": other, "reason": "short"}
        ).status_code
        == 422
    )
    assert assigned_to(world, aid) == first
    r = world.post(
        url,
        headers=world.manager,
        json={"officer_id": other, "reason": "Workload balancing for the week."},
    )
    assert r.status_code == 200 and r.json()["previous_officer_id"] == first
    assert assigned_to(world, aid) == other
    h = world.asg.history(aid)
    assert [x["kind"] for x in h] == ["auto", "override"]
    assert h[-1]["previous_officer_id"] == first and h[-1]["reason"].startswith("Workload")
    assert h[-1]["actor_role"] == "manager"
    entries = [e for e in world.svc.audit.entries(20) if e["action"] == "assignment.override"]
    # (ids can be masked by the audit PII guard when they contain a long digit run; names never are)
    assert entries and entries[0]["details"]["previous_officer"] in ("Meera Officer", "Dev Officer")
    assert entries[0]["details"]["reason"].startswith("Workload")
    assert world.svc.audit.verify()["ok"]
    # an officer cannot use the manager route
    assert (
        world.post(
            url, headers=world.officer, json={"officer_id": other, "reason": "Trying it out here."}
        ).status_code
        == 403
    )


def test_cross_case_access_is_denied(world):
    aid, *_ = uploaded_case(world)
    make_worker(world).drain()
    mine = assigned_to(world, aid)
    off1 = world.officer if mine == uid(world, "off@example.com") else world.officer2
    off2 = world.officer2 if off1 is world.officer else world.officer
    # the assigned officer sees supervisor internals; the other officer does not and cannot run it
    ok = world.get(f"/api/applications/{aid}/agentic", headers=off1).json()
    assert "supervisor" in ok
    assert ok["assignment"]["officer"]["display_name"] in ("Meera Officer", "Dev Officer")
    other = world.get(f"/api/applications/{aid}/agentic", headers=off2).json()
    assert "supervisor" not in other and "assignment" not in other
    assert world.post(f"/api/applications/{aid}/supervisor/run", headers=off2).status_code in (
        403,
        404,
    )
    assert (
        world.post(f"/api/applications/{aid}/supervisor/run", headers=world.owner).status_code
        == 403
    )
    # the original file only opens for the assigned officer (existing rule, still holding)
    d = world.svc.documents(aid)[0]["id"]
    world.svc.cfg.original_view = True
    assert world.get(
        f"/api/officer/applications/{aid}/documents/{d}/content", headers=off2
    ).status_code in (403, 404)
    # another business owner cannot even learn the case exists
    assert world.get(f"/api/applications/{aid}/agentic", headers=world.owner2).status_code == 404
    # the owner sees the officer's professional name only
    own = world.get(f"/api/applications/{aid}/agentic", headers=world.owner).json()
    assert set(own["assigned_officer"]) == {"display_name"}
    assert "supervisor" not in own and "assignment" not in own


@pytest.mark.mocked_model
def test_model_may_recommend_from_an_anonymised_list_but_backend_validates(world):
    seen = []

    def script(task, facts):
        seen.append(facts)
        return {"officer_ref": "C2", "explanation": "Lower workload."}

    svc = AssignmentService(world.svc, FakeModel(script))
    aid = mk_case(world)
    res = svc.assign(aid)
    assert res["mode"] == "model" and res["explanation"] == "Lower workload."
    blob = str(seen)
    assert "Officer" not in blob and "@" not in blob  # anonymised: refs and workload only
    assert {c["ref"] for c in seen[0]["candidates"]} == {"C1", "C2"}
    chosen = assigned_to(world, aid)
    order = world.asg.candidates(
        world.svc.row(aid) | {"assigned_officer_id": None}, {"level": "standard"}
    )
    assert chosen in {c["id"] for c in order}

    bad = AssignmentService(world.svc, FakeModel(lambda t, f: {"officer_ref": "C9"}))
    aid2 = mk_case(world, "Two")
    r2 = bad.assign(aid2)
    assert r2["mode"] == "deterministic" and assigned_to(world, aid2)
