"""Three product roles, with a migration plan that never silently elevates anyone.

Product roles: owner (Business Owner), officer (KYC Officer), manager.
Legacy: `users.role` already holds only those three (the old "client" was renamed "owner"), but
officers carry a legacy `staff_level` (credit_officer, junior_reviewer, auditor) with different
powers. The unified officer can work cases assigned to them. A restricted legacy user keeps exactly
their current effective permissions until a manager approves the move (a `role_migrations` row).
Nothing in this module changes anyone's permissions except `decide_migration(approve=True)`.
"""

from __future__ import annotations

from datetime import UTC, datetime

from finai.ids import opaque_id

PRODUCT_ROLES = ("owner", "officer", "manager")
ROLE_LABELS = {"owner": "Business Owner", "officer": "KYC Officer", "manager": "Manager"}
LEGACY_LEVELS = ("credit_officer", "junior_reviewer", "auditor")
# A legacy level with the full unified-officer power set: renaming it elevates nobody.
FULL_OFFICER_LEVEL = "credit_officer"
RESTRICTED_LEVELS = ("junior_reviewer", "auditor")

CAPABILITIES = {
    "credit_officer": frozenset({"read_case", "correct_extraction", "record_decision"}),
    "junior_reviewer": frozenset({"read_case", "correct_extraction"}),
    "auditor": frozenset({"read_case", "read_audit"}),
}
UNIFIED_OFFICER = CAPABILITIES["credit_officer"]


def _now() -> str:
    return datetime.now(UTC).isoformat()


def public_roles() -> list[dict]:
    """The only roles any UI-facing list may show."""
    return [{"role": r, "label": ROLE_LABELS[r]} for r in PRODUCT_ROLES]


def product_role(user) -> str:
    """Normalise to one of the three roles (legacy aliases map; unknown values map to nothing)."""
    r = {"client": "owner"}.get(user.role, user.role)
    if r not in PRODUCT_ROLES:
        raise ValueError("not a product role")
    return r


def effective_capabilities(user) -> frozenset[str]:
    """What this user can do on cases they may see. Restricted legacy officers stay restricted."""
    if user.role == "manager":
        return frozenset({"read_case", "read_audit", "assign", "manage_staff"})
    if user.role == "owner":
        return frozenset({"own_case"})
    if user.role == "officer" and user.is_active:
        return CAPABILITIES.get(user.staff_level or "", frozenset())
    return frozenset()


def plan_migrations(db) -> list[dict]:
    """Idempotently record one row per legacy officer level. credit_officer is a pure rename (same
    capabilities) and is recorded as approved by `system`; restricted levels stay `pending`."""
    created = []
    for u in db.run("SELECT id, staff_level FROM users WHERE role='officer'"):
        lvl = u["staff_level"]
        if lvl not in LEGACY_LEVELS:
            continue
        if db.run("SELECT 1 AS x FROM role_migrations WHERE user_id=?", (u["id"],)):
            continue  # one plan row per account; the legacy role stays on it as history
        auto = lvl == FULL_OFFICER_LEVEL
        mid = opaque_id("rm")
        db.run(
            "INSERT INTO role_migrations(id,user_id,legacy_role,proposed_role,status,approver_id,reason,"
            "created_at,decided_at) VALUES(?,?,?,?,?,?,?,?,?)",
            (
                mid,
                u["id"],
                lvl,
                "officer",
                "approved" if auto else "pending",
                "system" if auto else None,
                "Same capabilities as the unified officer; label change only." if auto else None,
                _now(),
                _now() if auto else None,
            ),
        )
        created.append({"id": mid, "user_id": u["id"], "legacy_role": lvl, "status": "pending"})
    return created


def list_migrations(db) -> list[dict]:
    return [
        dict(r)
        for r in db.run(
            "SELECT m.*, u.full_name AS user_name FROM role_migrations m JOIN users u ON u.id=m.user_id "
            "ORDER BY m.created_at, m.id"
        )
    ]


class MigrationError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status, self.message = status, message


def decide_migration(db, audit, manager, migration_id: str, approve: bool, reason: str) -> dict:
    """Only a manager decides. Approve unifies the user's officer powers; reject leaves them as
    they were. The legacy role stays on the row, and the decision is audited."""
    reason = (reason or "").strip()
    if not 10 <= len(reason) <= 500:
        raise MigrationError(422, "Give a reason of 10 to 500 characters.")
    rows = db.run("SELECT * FROM role_migrations WHERE id=?", (migration_id,))
    if not rows:
        raise MigrationError(404, "Unknown migration.")
    m = dict(rows[0])
    if m["status"] != "pending":
        raise MigrationError(409, "This migration was already decided.")
    if m["user_id"] == manager.id:
        raise MigrationError(409, "Managers cannot approve their own role change.")
    with db.tx(f"role-migration:{migration_id}"):
        won = db.run(
            "UPDATE role_migrations SET status=?, approver_id=?, reason=?, decided_at=? "
            "WHERE id=? AND status='pending' RETURNING id",
            ("approved" if approve else "rejected", manager.id, reason, _now(), migration_id),
        )
        if not won:
            raise MigrationError(409, "This migration was already decided.")
        if approve:
            db.run(
                "UPDATE users SET staff_level=? WHERE id=? AND role='officer'",
                (FULL_OFFICER_LEVEL, m["user_id"]),
            )
    audit.append(
        manager.id,
        manager.role,
        "role.migration." + ("approved" if approve else "rejected"),
        m["user_id"],
        {"legacy_role": m["legacy_role"], "proposed": m["proposed_role"], "reason": reason},
    )
    return {
        "id": migration_id,
        "status": "approved" if approve else "rejected",
        "legacy_role": m["legacy_role"],
    }
