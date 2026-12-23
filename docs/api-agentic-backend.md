# Agentic backend API (for front-end work)

All routes need `Authorization: Bearer <token>` (existing auth) unless noted. Errors are
`{"detail": "..."}`. Owner and officer payloads pass the output gate. Ids are opaque strings.
Roles exposed to UI: **owner** (Business Owner), **officer** (KYC Officer), **manager**.

## Vocabulary

**Document / case status** (`status` / `stage.key` → label):

| key | label |
|---|---|
| `received` | Received |
| `queued` | Queued |
| `reading` | Reading |
| `checking` | Checking |
| `investigation` | Investigation |
| `additional_documents_required` | Additional Documents Required |
| `officer_review` | Officer Review |
| `completed` | Completed |

Case `stage` additionally uses `awaiting_documents` ("Awaiting documents") before any upload.
The case stage is the least-advanced document status, except any document needing replacement
makes the case `additional_documents_required`; a decided case is `completed`.

**Action modes** (supervisor/assignment): `model`, `deterministic`, `sample`, `unavailable`,
`human_review_required`. `sample` = the deployment is in sample AI mode (no model asked).

**Supervisor actions**: `read_documents`, `request_alternative_extraction`, `run_investigation`,
`prepare_case_report`, `assign_officer`, `request_document_replacement`, `route_to_officer_review`,
`wait_for_worker`, `complete`.

**Run status**: `queued`, `running`, `waiting`, `completed`, `escalated`, `failed`.

---

## Owner / officer / manager: case status

### `GET /api/applications/{app_id}/agentic`
Owner of the case, the assigned or triage officer, or a manager. 404 for anyone else.
Owner (and non-assigned officer) response:

```json
{
  "application_id": "APP-1a2b3c4d",
  "stage": {"key": "officer_review", "label": "Officer Review"},
  "documents": [
    {"id": "doc-ab12cdx34ef56x78ab90cd", "filename": "gst.pdf", "status": "officer_review",
     "status_label": "Officer Review", "detail": null, "updated_at": "2026-12-22T10:00:00+00:00"},
    {"id": "doc-…", "filename": "scan.pdf", "status": "additional_documents_required",
     "status_label": "Additional Documents Required",
     "detail": "We could not read this file. Please upload a clearer copy.", "updated_at": "…"}
  ],
  "assigned_officer": {"display_name": "Meera Officer"},
  "timeline": [{"at": "…", "step": "Reading your documents", "status": "succeeded"}],
  "document_versions": [{"logical_id": "doc-…", "document_id": "doc-…", "version": 1, "status": "superseded"},
                        {"logical_id": "doc-…", "document_id": "doc-…", "version": 2, "status": "current"}]
}
```
`assigned_officer` is `null` until assigned and carries the professional name only. Superseded
files are not listed in `documents`.

The **assigned officer and managers** additionally get:

```json
{
  "supervisor": {
    "run": {"status": "completed", "iteration": 5, "max_iterations": 12, "retries_used": 0,
            "retry_budget": 3, "stop_reason": null, "started_at": "…", "updated_at": "…", "completed_at": "…"},
    "actions": [{"seq": 1, "action": "prepare_case_report", "target": null,
                 "mode": "sample", "fallback_reason": null, "status": "succeeded", "attempts": 1,
                 "explanation": "Case results are current; the report needs refreshing.",
                 "evidence_ids": [], "error_code": null, "created_at": "…", "completed_at": "…",
                 "result": {"report_hook": "not_installed"}}],
    "rejected_proposals": [{"action": "approve_application", "reason": "unknown_tool", "at": "…"}]
  },
  "assignment": {"state": "assigned", "officer": {"display_name": "Meera Officer"}, "complexity": "standard", "due_at": "…",
                 "mode": "sample",
                 "history": [{"kind": "auto", "previous_officer": null, "new_officer": "Meera Officer",
                              "mode": "sample", "reason": null, "actor_role": "system", "created_at": "…"}]},
  "communications": [{"kind": "replacement_request", "disposition": "published|draft",
                      "created_by": "agent:communication", "generation_mode": "deterministic|model|sample",
                      "template_id": "replacement_request", "gate_result": "passed", "created_at": "…"}],
  "jobs": [ /* processing jobs without row ids: document_id, stage, status, attempts, … */ ],
  "recommendation_overrides": [{"agent": "supervisor", "override_value": "…", "reason": "…", "created_at": "…"}]
}
```
`assignment.state` ∈ `assigned | pending_assignment | unassigned`. These owner/officer payloads pass the
output gate, so they contain professional names and opaque document/application ids only: row ids
and user ids (random hex can resemble a phone number to the gate) are omitted. Manager `/ops/*`
payloads are not gated and do include officer ids, which the control endpoints need.

### `POST /api/applications/{app_id}/documents/{doc_id}/replace`  (owner, multipart `file`)
Replaces ONE document. Old version preserved. Response:
```json
{"id": "doc-new…", "replaces": "doc-old…", "version": 2, "original_filename": "pan2.pdf", "stage": "queued"}
```
Errors: 404 unknown/foreign document, 409 already replaced / decided / identical file already
present, 422/413 file validation. Side effects: one new job, notifications for owner and assigned
officer, an automatic owner status message, supervisor run restarted.

### `POST /api/applications/{app_id}/supervisor/run`  (assigned officer or manager)
Runs the supervisor now. Response `{"status": "waiting|completed|escalated|busy", "executed": 2, "stop_reason": null}`.
403 for owners and non-assigned officers.

### `GET /api/notifications?unread_only=false`
`{"notifications": [{"id","application_id","kind","body","created_at","read_at"}], "unread": 1}`.
Kinds: `case_assigned`, `case_reassigned`, `ready_for_review`, `document_replaced`,
`replacement_received`, `status_update`, `replacement_request`, `clarification_request`.
### `POST /api/notifications/{id}/read` → `{"read": true}`

### `GET /api/roles` (public)
`{"roles": [{"role": "owner", "label": "Business Owner"}, {"role": "officer", "label": "KYC Officer"}, {"role": "manager", "label": "Manager"}]}`

---

## Officer

* `GET /api/officer/assigned` → `{"cases": [ application summaries assigned to me, not decided ]}`
* `GET /api/officer/availability` → `{"officer_id","availability","max_open_cases","open","weighted"}`
* `PATCH /api/officer/availability` `{"availability": "available|busy|away"}` → same shape. A change to
  `available` retries pending assignments.

Existing owner/officer routes are unchanged (chat drafts: agent drafts appear as `is_draft: true`
messages with audience `owner`; the officer edits/sends them with the existing
`PUT/POST /api/applications/{id}/chat/{msg}` routes).

---

## Manager operations (`/api/manager/ops/*`, manager only; 403 otherwise)

### `GET /api/manager/ops/overview`
Everything below in one payload; every number is computed from stored records.
```json
{
  "generated_at": "…",
  "cases": {"total": 12, "completed": 4, "pending": 8, "by_status": {"in_review": 5, "decided": 4, "draft": 3}, "pending_assignment": 1},
  "jobs": {"by_status": {"queued": 1, "running": 0, "succeeded": 30, "needs_human": 2, "failed": 0},
           "retries": 3, "expired_leases": 0, "in_flight_by_stage": {"queued": 1},
           "processing_seconds": {"count": 30, "p50": 4.2, "p95": 19.8, "max": 31.0},
           "waiting_seconds": {"count": 30, "p50": 2.0, "p95": 90.5, "max": 120.0}},
  "supervisor": {"runs_by_status": {"completed": 8, "waiting": 3, "escalated": 1},
                 "actions_by_mode": {"model": 0, "deterministic": 4, "sample": 55, "unavailable": 0, "human_review_required": 2},
                 "succeeded_actions_by_type": {"assign_officer": 9},
                 "model_fallbacks": {"model_error": 4},
                 "model_proposals_rejected": {"unknown_tool": 1},
                 "failed_actions": 0},
  "officers": [{"officer_id": "…", "display_name": "Meera Officer", "staff_level": "credit_officer", "branch": "Lakeshore Branch",
                "active": true, "availability": "available", "open_cases": 3, "weighted_load": 4,
                "max_open_cases": 15, "capacity_left": 12, "last_assigned_at": "…"}],
  "assignments": {"by_kind": {"auto": 9, "override": 1, "pending": 1}, "auto_by_mode": {"sample": 9},
                  "recent": [{"application_id": "…", "kind": "auto", "previous_officer_id": null, "new_officer_id": "…",
                              "mode": "sample", "reason": null, "actor_role": "system", "at": "…"}]},
  "exceptions": [{"type": "job_needs_human|job_failed|supervisor_escalated|supervisor_failed|supervisor_stuck_lease|pending_assignment|case_escalated",
                  "application_id": "…", "code": "corrupt", "stage": "reading", "at": "…"}],
  "workers": {"workers": [{"worker_id","alive","last_seen","ocr_engine","ai_mode","jobs_done"}], "alive": 1,
              "ocr_engines": ["rapidocr"], "ai_modes": ["sample"], "pipeline_version": "ai-1.0.0"},
  "evaluation": {"status": "not_run", "note": "…"},
  "assignment_policy": { /* see docs/agentic-architecture.md */ },
  "recent_audit": [{"id": 1, "action": "assignment.auto", "target": "APP-…", "actor_role": "system", "details": {}, "at": "…"}]
}
```
`evaluation.status` is `available` (with `results`, read from `FINAI_EVAL_RESULTS` or
`data/eval_results.json`) or `not_run`. Business names and document text are never included.

### Drill-down
* `GET /api/manager/ops/jobs?status=&limit=` → `{"metrics": {…jobs…}, "jobs": [{"id","application_id","document_id","stage","status","attempts","max_attempts","failure_code","created_at","updated_at","completed_at"}]}`
* `GET /api/manager/ops/supervisor/runs?status=&limit=` → `{"metrics": {…}, "runs": [{"id","application_id","status","trigger","iteration","max_iterations","retries_used","retry_budget","stop_reason",…}]}`
* `GET /api/manager/ops/supervisor/runs/{app_id}` → `{"run": {…}, "actions": [ as in case view ], "rejected_proposals": [...]}`
* `POST /api/manager/ops/supervisor/tick` → `{"runs_with_actions": 2, "pending_assignments_assigned": 0}`
* `GET /api/manager/ops/officers` → `{"officers": […], "policy": {…}}`
* `GET /api/manager/ops/assignments`, `GET /api/manager/ops/exceptions`, `GET /api/manager/ops/workers`,
  `GET /api/manager/ops/evaluation`, `GET /api/manager/ops/audit?limit=` (`{"entries": [...], "chain": {"ok": true}}`)
* `GET /api/manager/ops/decisions?limit=` (authorised decision review):
  `{"decisions": [{"application_id","seq","decision","reason","decided_by","assigned_officer","decided_by_assigned_officer","recorded_at"}]}`

### Controls
* `PATCH /api/manager/ops/officers/{officer_id}/availability` `{"availability": "available|busy|away", "max_open_cases": 15}` →
  `{"officer_id","availability","max_open_cases","open","weighted"}`; 422 invalid value, 404 not an officer. Retries pending assignments.
* `POST /api/manager/ops/assignments/retry` → `{"assigned": 1}`
* `POST /api/manager/ops/applications/{app_id}/reassign` `{"officer_id": "…", "reason": "≥10 chars"}` →
  `{"application_id","previous_officer_id","new_officer_id"}`. 422 short reason / inactive or non-assignable officer;
  409 decided or same officer. Prior state is kept in `assignment_events`; audited.
* `POST /api/manager/ops/applications/{app_id}/recommendation-override`
  `{"agent": "supervisor|investigator|case_partner", "value": "…", "reason": "≥10 chars"}` →
  `{"id","application_id","agent","prior": {…agent's stored recommendation…}}`. The agent's own record is untouched.
* Role migration (see `docs/roles-migration.md`):
  `GET /api/manager/ops/role-migrations` → `{"roles": […3…], "migrations": [{"id","user_id","user_name","legacy_role","proposed_role","status","approver_id","reason","created_at","decided_at"}]}`;
  `POST /api/manager/ops/role-migrations/plan` → `{"created": [...], "migrations": [...]}` (idempotent);
  `POST /api/manager/ops/role-migrations/{id}/decide` `{"approve": true, "reason": "≥10 chars"}` →
  `{"id","status": "approved|rejected","legacy_role"}`; 409 already decided.

### Two audit feeds with different shapes (kept as is)
* `GET /api/manager/ops/audit?limit=` (limit 1..100) returns the **operations view**: only agentic,
  assignment, role, AI, decision and document-replacement actions, with renamed keys:
  `{"entries": [{"id", "action", "target", "actor_role", "details", "at"}], "chain": {...}}`.
* `GET /api/manager/audit?limit=&offset=` (manager or auditor; limit 1..500) returns the **raw log**,
  every action, newest first, with the stored column names:
  `{"entries": [{"id", "actor_user_id", "actor_role", "action", "target_id", "details_json",
  "details", "prev_hash", "entry_hash", "created_at"}], "chain": {...}}`.
Mapping: `target` = `target_id`, `at` = `created_at`; the ops feed omits actor id and hashes.

### Existing manager routes kept and verified
Invite codes `POST/GET/DELETE /api/manager/invite-codes`, staff activation/suspension
`GET /api/manager/staff`, `PATCH /api/manager/staff/{id}` (`is_active`, `staff_level`), audit
`GET /api/manager/audit`, legacy manual assign `POST /api/manager/applications/{id}/assign`
(still works; now recorded in `assignment_events` as `override`/`legacy manual assignment`).

## Removed / changed
* `GET /api/officer/packets/{id}/forecast`, `/api/officer/forecasts`,
  `/api/officer/applications/{id}/forecast` → **410 Gone** (`docs/loan-deprecation.md`).
* New applications accept only `journey_type: "full_onboarding"` (the loan review journey is retired; existing rows are untouched).
* The `get_forecast_summary` MCP tool no longer exists.
