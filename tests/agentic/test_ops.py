import json
from datetime import UTC, datetime, timedelta

from tests.agentic.conftest import make_worker, uid, uploaded_case
from tests.ai.conftest import new_case, upload


def seed_jobs(world, durations):
    t0 = datetime(2026, 12, 20, 10, 0, tzinfo=UTC)
    for i, d in enumerate(durations):
        world.svc.db.run(
            "INSERT INTO processing_jobs(id,application_id,document_id,document_version,document_sha256,"
            "pipeline_version,stage,status,attempts,max_attempts,next_attempt_at,created_at,updated_at,completed_at) "
            "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (f"job-seed{i}", "APP-X", f"doc-{i}", 1, f"{i:064d}", "ai-1.0.0", "officer_review",
             "succeeded", 2 if i == 0 else 1, 3, t0.isoformat(), t0.isoformat(), t0.isoformat(),
             (t0 + timedelta(seconds=d)).isoformat()),
        )  # fmt: skip


def seed_actions(world, modes):
    now = datetime.now(UTC).isoformat()
    world.svc.db.run(
        "INSERT INTO supervisor_runs(id,application_id,status,next_tick_at,started_at,updated_at) VALUES('run-s','APP-X','waiting',?,?,?)",
        (now, now, now),
    )
    for i, m in enumerate(modes):
        world.svc.db.run(
            "INSERT INTO agent_actions(id,run_id,application_id,seq,action,mode,status,idempotency_key,created_at) "
            "VALUES(?,?,?,?,?,?,?,?,?)",
            (f"act-s{i}", "run-s", "APP-X", i, "wait_for_worker", m, "succeeded", f"k{i}", now),
        )


def ov(world):
    r = world.get("/api/manager/ops/overview", headers=world.manager)
    assert r.status_code == 200, r.text
    return r.json()


def test_ops_is_manager_only(world):
    for h in (world.owner, world.officer):
        for p in ("overview", "jobs", "officers", "exceptions", "decisions", "supervisor/runs"):
            assert world.get(f"/api/manager/ops/{p}", headers=h).status_code == 403
    assert world.get("/api/manager/ops/overview").status_code == 401


def test_processing_time_stats_and_job_counts_come_from_the_database(world):
    empty = ov(world)["jobs"]
    assert empty["processing_seconds"] == {"count": 0, "p50": None, "p95": None, "max": None}
    seed_jobs(world, [1, 2, 3, 4, 100])
    j = ov(world)["jobs"]
    assert j["by_status"]["succeeded"] == 5 and j["retries"] == 1
    assert j["processing_seconds"] == {"count": 5, "p50": 3.0, "p95": 100.0, "max": 100.0}
    seed_jobs_more = world.svc.db.run("SELECT COUNT(*) AS n FROM processing_jobs")[0]["n"]
    assert seed_jobs_more == 5
    world.svc.db.run("DELETE FROM processing_jobs WHERE id IN ('job-seed4','job-seed3')")
    assert (
        ov(world)["jobs"]["processing_seconds"]["max"] == 3.0
    )  # changes with the data: not hardcoded


def test_time_in_the_queue_is_not_counted_as_reading_time(world):
    seed_jobs(world, [100])
    began = datetime(2026, 12, 20, 10, 1, 30, tzinfo=UTC)
    for i, at in enumerate((began - timedelta(seconds=40), began, began + timedelta(hours=1))):
        world.svc.db.run(
            "INSERT INTO case_events(id,application_id,document_id,stage,created_at) VALUES(?,?,?,?,?)",
            (f"ev-{i}", "APP-X", "doc-0", "reading", at.isoformat()),
        )
    j = ov(world)["jobs"]
    assert j["processing_seconds"] == {"count": 1, "p50": 10.0, "p95": 10.0, "max": 10.0}
    assert j["waiting_seconds"] == {"count": 1, "p50": 90.0, "p95": 90.0, "max": 90.0}


def test_action_modes_are_counted_separately(world):
    seed_actions(
        world,
        ["model"] * 2 + ["sample"] * 3 + ["deterministic", "unavailable", "human_review_required"],
    )
    m = ov(world)["supervisor"]
    assert m["actions_by_mode"] == {
        "model": 2, "sample": 3, "deterministic": 1, "unavailable": 1, "human_review_required": 1,
    }  # fmt: skip
    assert m["runs_by_status"] == {"waiting": 1}
    runs = world.get("/api/manager/ops/supervisor/runs", headers=world.manager).json()
    assert runs["runs"][0]["application_id"] == "APP-X"


def test_overview_after_a_real_run_matches_stored_records(world):
    aid, *_ = uploaded_case(world)
    make_worker(world).drain()
    o = ov(world)
    assert o["cases"]["total"] == 1 and o["cases"]["pending"] == 1 and o["cases"]["completed"] == 0
    assert (
        o["jobs"]["by_status"]["succeeded"] == 2 and o["jobs"]["processing_seconds"]["count"] == 2
    )
    assert sum(o["supervisor"]["actions_by_mode"].values()) == len(
        world.svc.db.run("SELECT id FROM agent_actions WHERE status<>'rejected'")
    )
    assert o["assignments"]["by_kind"]["auto"] == 1
    holders = [x for x in o["officers"] if x["open_cases"]]
    assert (
        len(holders) == 1 and holders[0]["officer_id"] == world.svc.row(aid)["assigned_officer_id"]
    )
    assert o["evaluation"]["status"] == "not_run"
    assert o["workers"]["alive"] == 1 and o["workers"]["workers"][0]["jobs_done"] == 2
    assert any(a["action"] == "assignment.auto" for a in o["recent_audit"])
    blob = json.dumps(o)
    assert "Test Traders" not in blob and "business_name" not in blob  # no customer identifiers


def test_exceptions_pending_assignment_failed_jobs_and_escalations(world):
    for e in ("off@example.com", "off2@example.com"):
        world.asg.upsert_profile(uid(world, e), "away")
    aid = new_case(world)
    world.asg.assign(aid)
    upload(world, aid, "bad.pdf", b"%PDF-1.4\n not really a pdf")
    assert make_worker(world).drain() == ["needs_human"]
    ex = world.get("/api/manager/ops/exceptions", headers=world.manager).json()["exceptions"]
    types = {e["type"] for e in ex}
    assert {"pending_assignment", "job_needs_human"} <= types
    assert [e for e in ex if e["type"] == "job_needs_human"][0]["code"] == "corrupt"


def test_officer_controls_invites_activation_availability(world):
    inv = world.post(
        "/api/manager/invite-codes",
        headers=world.manager,
        json={"branch": "Lakeshore Branch", "staff_level": "credit_officer", "days": 3},
    )
    assert inv.status_code == 200 and inv.json()["code"]
    assert any(
        c["code"] == inv.json()["code"]
        for c in world.get("/api/manager/invite-codes", headers=world.manager).json()
    )
    off = uid(world, "off@example.com")
    r = world.patch(f"/api/manager/staff/{off}", headers=world.manager, json={"is_active": False})
    assert r.status_code == 200 and r.json()["is_active"] is False
    row = [o for o in ov(world)["officers"] if o["officer_id"] == off][0]
    assert row["active"] is False
    world.patch(f"/api/manager/staff/{off}", headers=world.manager, json={"is_active": True})
    a = world.patch(
        f"/api/manager/ops/officers/{off}/availability",
        headers=world.manager,
        json={"availability": "busy", "max_open_cases": 5},
    )
    assert a.json()["availability"] == "busy" and a.json()["max_open_cases"] == 5
    assert (
        world.patch(
            f"/api/manager/ops/officers/{off}/availability",
            headers=world.manager,
            json={"availability": "gone"},
        ).status_code
        == 422
    )
    mine = world.patch(
        "/api/officer/availability", headers=world.officer2, json={"availability": "away"}
    )
    assert mine.json()["availability"] == "away"
    assert (
        world.patch(
            "/api/officer/availability", headers=world.owner, json={"availability": "away"}
        ).status_code
        == 403
    )
    assert (
        world.get("/api/officer/availability", headers=world.officer2).json()["availability"]
        == "away"
    )
    assert (
        world.patch(
            f"/api/manager/ops/officers/{uid(world, 'owner@example.com')}/availability",
            headers=world.manager,
            json={"availability": "busy"},
        ).status_code
        == 404
    )


def test_recommendation_override_requires_reason_and_stores_prior_state(world):
    aid, *_ = uploaded_case(world)
    make_worker(world).drain()
    url = f"/api/manager/ops/applications/{aid}/recommendation-override"
    body = {"agent": "supervisor", "value": "route_to_officer_review", "reason": "short"}
    assert world.post(url, headers=world.manager, json=body).status_code == 422
    assert (
        world.post(
            url, headers=world.officer, json={**body, "reason": "Officer should not do this."}
        ).status_code
        == 403
    )
    ok = world.post(
        url, headers=world.manager, json={**body, "reason": "Manager reviewed the case notes."}
    )
    assert ok.status_code == 200 and ok.json()["prior"]["action"] == "complete"
    row = world.svc.db.run("SELECT prior_json, reason FROM recommendation_overrides")[0]
    assert json.loads(row["prior_json"])["mode"] == "sample"
    inv = world.post(
        url,
        headers=world.manager,
        json={
            "agent": "investigator",
            "value": "escalate",
            "reason": "Needs escalation per policy.",
        },
    )
    assert inv.status_code == 200 and "recommended_next_action" in inv.json()["prior"]
    assert any(e["action"] == "recommendation.override" for e in world.svc.audit.entries(10))
    # the officer (assigned) sees overrides in the case view
    off = (
        world.officer
        if world.svc.row(aid)["assigned_officer_id"] == uid(world, "off@example.com")
        else world.officer2
    )
    v = world.get(f"/api/applications/{aid}/agentic", headers=off).json()
    assert len(v["recommendation_overrides"]) == 2


def test_authorised_decision_review_lists_who_decided(world):
    aid, *_ = uploaded_case(world)
    make_worker(world).drain()
    assigned = world.svc.row(aid)["assigned_officer_id"]
    name = world.svc.db.run("SELECT full_name FROM users WHERE id=?", (assigned,))[0]["full_name"]
    world.svc.db.run(
        "INSERT INTO decisions(packet_id,seq,decision,reason,officer,recorded_at) VALUES(?,?,?,?,?,?)",
        (
            aid,
            1,
            "REQUEST_RESCAN",
            "Needs clearer GST copy for review.",
            name,
            datetime.now(UTC).isoformat(),
        ),
    )
    rows = world.get("/api/manager/ops/decisions", headers=world.manager).json()["decisions"]
    assert rows[0]["application_id"] == aid and rows[0]["decided_by_assigned_officer"] is True
    world.svc.db.run("UPDATE decisions SET officer='Someone Else'")
    rows = world.get("/api/manager/ops/decisions", headers=world.manager).json()["decisions"]
    assert rows[0]["decided_by_assigned_officer"] is False


def test_manual_tick_and_pending_retry_endpoints(world):
    r = world.post("/api/manager/ops/supervisor/tick", headers=world.manager)
    assert r.status_code == 200 and set(r.json()) == {
        "runs_with_actions",
        "pending_assignments_assigned",
    }
    assert world.post("/api/manager/ops/assignments/retry", headers=world.manager).json() == {
        "assigned": 0
    }
    aid, *_ = uploaded_case(world)
    out = world.post(f"/api/applications/{aid}/supervisor/run", headers=world.manager)
    assert out.status_code == 200 and out.json()["status"] == "waiting"
    n = world.get("/api/notifications", headers=world.officer).json()
    assert "notifications" in n
