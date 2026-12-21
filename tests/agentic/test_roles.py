from tests.agentic.conftest import uid

from finai.ai import roles
from finai.auth.repo import STAFF_LEVELS


def test_only_three_product_roles_are_listed(world):
    r = world.get("/api/roles").json()
    assert [x["role"] for x in r["roles"]] == ["owner", "officer", "manager"]
    assert [x["label"] for x in r["roles"]] == ["Business Owner", "KYC Officer", "Manager"]
    assert set(STAFF_LEVELS) >= set(roles.LEGACY_LEVELS)  # legacy levels stay stored, not listed


def _legacy_user(world, email, level):
    from finai.auth import security as sec

    return world.svc.db.run(  # direct insert: a pre-existing legacy account
        "INSERT INTO users(id,email,full_name,password_hash,role,staff_level,organization,branch,is_active,"
        "email_verified,created_at) VALUES(?,?,?,?,?,?,?,?,1,1,?) RETURNING id",
        ("u-" + email[:6], email, "Legacy " + level, sec.hash_password("Zq9!longpassword"), "officer",
         level, "Lakeshore Branch", "Lakeshore Branch", "2026-01-01T00:00:00+00:00"),
    )[0]["id"]  # fmt: skip


def test_migration_never_silently_elevates(world):
    jr = _legacy_user(world, "junior@example.com", "junior_reviewer")
    au = _legacy_user(world, "audit@example.com", "auditor")
    before = {
        u: roles.effective_capabilities(world.app.state.auth.users.by_id(u)) for u in (jr, au)
    }
    assert "record_decision" not in before[jr] and before[au] == {"read_case", "read_audit"}
    r = world.post("/api/manager/ops/role-migrations/plan", headers=world.manager)
    assert r.status_code == 200
    rows = {m["user_id"]: m for m in r.json()["migrations"]}
    assert rows[jr]["status"] == "pending" and rows[au]["status"] == "pending"
    # planning changed nobody's effective permissions
    for u in (jr, au):
        assert roles.effective_capabilities(world.app.state.auth.users.by_id(u)) == before[u]
    # credit officers are a pure rename and recorded as such
    co = [m for m in r.json()["migrations"] if m["legacy_role"] == "credit_officer"]
    assert co and all(m["status"] == "approved" and m["approver_id"] == "system" for m in co)
    mid = rows[jr]["id"]
    url = f"/api/manager/ops/role-migrations/{mid}/decide"
    assert (
        world.post(
            url, headers=world.officer, json={"approve": True, "reason": "I want more power."}
        ).status_code
        == 403
    )
    assert (
        world.post(
            url, headers=world.manager, json={"approve": True, "reason": "short"}
        ).status_code
        == 422
    )
    # still restricted until a manager approves
    assert "record_decision" not in roles.effective_capabilities(
        world.app.state.auth.users.by_id(jr)
    )
    ok = world.post(
        url, headers=world.manager, json={"approve": True, "reason": "Completed officer training."}
    )
    assert ok.status_code == 200 and ok.json()["legacy_role"] == "junior_reviewer"
    assert "record_decision" in roles.effective_capabilities(world.app.state.auth.users.by_id(jr))
    # rejection leaves the auditor restricted; history rows keep the legacy role
    no = world.post(
        f"/api/manager/ops/role-migrations/{rows[au]['id']}/decide",
        headers=world.manager, json={"approve": False, "reason": "Stays read-only for audit."},
    )  # fmt: skip
    assert no.json()["status"] == "rejected"
    assert roles.effective_capabilities(world.app.state.auth.users.by_id(au)) == {
        "read_case",
        "read_audit",
    }
    assert (
        world.post(
            url, headers=world.manager, json={"approve": True, "reason": "Deciding it twice."}
        ).status_code
        == 409
    )
    again = world.post("/api/manager/ops/role-migrations/plan", headers=world.manager).json()
    assert again["created"] == []  # idempotent
    acts = {e["action"] for e in world.svc.audit.entries(50)}
    assert {"role.migration.approved", "role.migration.rejected"} <= acts
    assert uid(world, "manager@kycbot.test")
