"""The automatic workflow with several cases and officers at once: nobody waits for an unrelated
case, no case is left without a person, and the manager's figures are the stored records."""

import pytest
from tests.agentic.conftest import make_worker, uid, uploaded_case

from finai.ai import worker as worker_module
from finai.ai.privacy import PrivacyBlocked

A, B = "off@example.com", "off2@example.com"


def officer_of(c, aid):
    return c.svc.row(aid)["assigned_officer_id"]


def overview(c):
    return c.get("/api/manager/ops/overview", headers=c.manager).json()


def notes(c, headers):
    return c.get("/api/notifications", headers=headers).json()["notifications"]


def set_active(c, email, active):
    r = c.patch(
        f"/api/manager/staff/{uid(c, email)}", headers=c.manager, json={"is_active": active}
    )
    assert r.status_code == 200, r.text


def test_a_finished_case_is_assigned_while_other_files_still_wait(world):
    first, *_ = uploaded_case(world)
    second, *_ = uploaded_case(world, world.owner2)
    w = make_worker(world)
    for _ in range(3):  # the cases take turns: first, second, first
        assert w.run_once() == "succeeded"
    assert world.queue.stats()["queued"] == 1  # the second case still has a file waiting
    assert officer_of(world, first) and not officer_of(world, second)


def test_a_case_the_privacy_gate_stopped_still_gets_an_officer(world, monkeypatch):
    def refuse(self, fields):
        raise PrivacyBlocked(["phone"])

    monkeypatch.setattr(worker_module.PrivacyGate, "sanitize_fields", refuse)
    aid, *_ = uploaded_case(world)
    make_worker(world).drain()
    assert officer_of(world, aid)
    assert world.sup.run_row(aid)["status"] == "completed"
    who = world.officer if officer_of(world, aid) == uid(world, A) else world.officer2
    assert any("ready for your review" in n["body"] for n in notes(world, who))
    assert world.get(f"/api/officer/cases/{aid}/workspace", headers=who).status_code == 200


def test_run_supervisor_now_reports_what_it_assigned(world):
    for e in (A, B):
        world.asg.upsert_profile(uid(world, e), "away")
    aid, *_ = uploaded_case(world)
    make_worker(world).drain()
    world.asg.upsert_profile(uid(world, A), "available")
    r = world.post("/api/manager/ops/supervisor/tick", headers=world.manager).json()
    assert officer_of(world, aid) == uid(world, A)
    assert r["pending_assignments_assigned"] == 1


def test_suspending_an_officer_moves_their_open_cases(world):
    world.asg.upsert_profile(uid(world, B), "away")
    aid, *_ = uploaded_case(world)
    make_worker(world).drain()
    assert officer_of(world, aid) == uid(world, A)
    world.asg.upsert_profile(uid(world, B), "available")
    set_active(world, A, False)
    assert officer_of(world, aid) == uid(world, B)
    assert world.asg.load_of(uid(world, A))["open"] == 0
    assert any(n["application_id"] == aid for n in notes(world, world.officer2))
    last = world.asg.history(aid)[-1]
    assert last["previous_officer_id"] == uid(world, A) and last["new_officer_id"] == uid(world, B)


def test_a_suspended_officers_case_waits_visibly_when_nobody_else_can_take_it(world):
    world.asg.upsert_profile(uid(world, B), "away")
    aid, *_ = uploaded_case(world)
    make_worker(world).drain()
    set_active(world, A, False)
    assert officer_of(world, aid) is None
    d = overview(world)
    assert d["cases"]["pending_assignment"] == 1
    assert [e["type"] for e in d["exceptions"]] == ["pending_assignment"]
    set_active(world, A, True)  # coming back is new capacity: no worker is needed
    assert officer_of(world, aid) == uid(world, A)


def test_one_broken_case_never_stops_the_others(world, monkeypatch):
    for e in (A, B):
        world.asg.upsert_profile(uid(world, e), "away")
    bad, *_ = uploaded_case(world)
    good, *_ = uploaded_case(world, world.owner2)
    make_worker(world).drain()
    world.asg.upsert_profile(uid(world, A), "available")
    real = world.asg.assign

    def assign(app_id, **kw):
        if app_id == bad:
            raise RuntimeError("broken")
        return real(app_id, **kw)

    monkeypatch.setattr(world.asg, "assign", assign)
    make_worker(world).drain()
    assert officer_of(world, good) == uid(world, A)


@pytest.mark.parametrize("capacity", [(1, 3)])
def test_the_dashboard_equals_the_stored_records(world, capacity):
    for e, cap in zip((A, B), capacity, strict=True):
        world.asg.upsert_profile(uid(world, e), "available", cap)
    ids = [uploaded_case(world, h)[0] for h in (world.owner, world.owner2) * 3]
    make_worker(world).drain(200)
    d, db = overview(world), world.svc.db

    def n(sql):
        return db.run(f"SELECT COUNT(*) AS n FROM {sql}")[0]["n"]

    load = {o["officer_id"]: o["open_cases"] for o in d["officers"]}
    assert (load[uid(world, A)], load[uid(world, B)]) == capacity
    assert sum(1 for i in ids if officer_of(world, i)) == 4
    assert d["cases"]["total"] == n("applications") == 6
    assert d["cases"]["pending_assignment"] == 2 == len(d["exceptions"])
    assert d["jobs"]["by_status"]["succeeded"] == n("processing_jobs WHERE status='succeeded'")
    assert sum(d["supervisor"]["actions_by_mode"].values()) == n(
        "agent_actions WHERE status<>'rejected'"
    )
    assert sum(d["supervisor"]["runs_by_status"].values()) == n("supervisor_runs") == 6
    assert d["assignments"]["by_kind"]["auto"] == n("assignment_events WHERE kind='auto'") == 4
    assert d["workers"]["alive"] == 1 and d["recent_audit"]
