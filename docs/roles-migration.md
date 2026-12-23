# Roles: three product roles and a non-elevating migration plan

Product roles shown anywhere in the UI or API role lists: **owner** (Business Owner), **officer**
(KYC Officer), **manager**. `GET /api/roles` returns exactly these.

## What the legacy code had
* `users.role` is already limited to `owner | officer | manager` (the old `client` was renamed
  `owner` by `Database.__init__`).
* Officers carry a legacy `staff_level`: `credit_officer` (read, correct extractions, record
  decisions), `junior_reviewer` (read, correct; cannot decide), `auditor` (read, read audit log; cannot
  correct or decide). They are still accepted by invite codes and `PATCH /api/manager/staff/{id}`;
  they are not listed as roles.

## Rules
1. No automatic elevation. A restricted legacy user (`junior_reviewer`, `auditor`) keeps exactly
   their current effective permissions (`finai.ai.roles.effective_capabilities`) until a manager
   approves.
2. `credit_officer → officer` is a pure rename (identical capabilities) and is recorded as
   `approved` by `system`.
3. Every legacy level gets a `role_migrations` row (`legacy_role`, `proposed_role`, `status`
   pending/approved/rejected, `approver_id`, `reason`, timestamps). The legacy role stays on the row
   permanently, so history is never lost.
4. Approve (manager, reason ≥10 chars, never for themselves) sets the user's `staff_level` to
   `credit_officer` (the unified officer power set) and audits `role.migration.approved`. Reject
   keeps the restricted level and audits `role.migration.rejected`.
5. Unified officers work only cases assigned to them: `can_see`, original-document viewing and the
   supervisor endpoints require the assigned officer; automatic assignment never selects an
   auditor.

## Operating the plan
1. `POST /api/manager/ops/role-migrations/plan` (idempotent) creates the rows.
2. `GET /api/manager/ops/role-migrations` lists them.
3. `POST /api/manager/ops/role-migrations/{id}/decide` `{approve, reason}` per user.

Nothing in the plan changes `users.role`; it never needs to.
