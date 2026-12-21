# Agentic architecture: supervisor, assignment, communication

Extends `docs/ai-pipeline.md` (durable jobs, Document Intelligence worker, Investigator). Nothing
here replaces those; the supervisor *orchestrates* them. Endpoint reference for front ends:
`docs/api-agentic-backend.md`.

## Agents and who owns what

| Agent | Code | Kind |
|---|---|---|
| Document Intelligence (reader/worker) | `finai/ai/worker.py`, `docread.py`, `extract.py` | rule code + OCR; durable jobs |
| Investigator, Case Partner hand-off | `finai/ai/investigator.py`, `briefing.py` | model *explains*, Python decides |
| **Supervisor** | `finai/ai/supervisor.py` | orchestrator (this document) |
| **Assignment** | `finai/ai/assignment.py` | trusted allocation service; model may recommend |
| **Communication** | `finai/ai/communication.py` | templates + gates; model may rephrase |

## Supervisor loop

```
 upload / replacement ──► durable job (processing_jobs) + supervisor_runs row (status=queued)
                                │
 worker loop (idle or after a job) ──► Supervisor.tick_due() ──► tick(app)
                                │
   ┌────────────────────────────▼──────────────────────────────────────────────────┐
   │ claim run lease (compare-and-set; expired lease = crashed holder, resume)     │
   │ repeat (bounded by max_iterations):                                            │
   │   1 inspect()      stored state → phase + fingerprint (ids, counts, statuses)  │
   │   2 plan()         ask model  "supervisor_next_action"  (typed schema)          │
   │                    else deterministic policy planner                            │
   │   3 validate()     tool allow-list · TRANSITIONS[phase] · target id exists ·    │
   │                    evidence ids exist in stored extractions · actor role        │
   │                    ✗ → record `rejected` action row, use policy planner         │
   │   4 idempotency    key = sha256(app|action|target|state fingerprint)            │
   │                    succeeded before → skip (never re-executed)                  │
   │   5 execute        narrow tool_<action>(ctx) with per-step timeout              │
   │   6 evaluate       ToolResult.outcome: progress | waiting | done | blocked      │
   │   7 persist        agent_actions row + supervisor_runs checkpoint               │
   │ stop on waiting / done / blocked / max_iterations / retry budget exhausted      │
   └─────────────────────────────────────────────────────────────────────────────────┘
        escalate (bounded + out of ideas): case → in_review, audit `supervisor.escalated`,
        an officer is assigned so a person owns it.
```

The model **only recommends**. It receives ids, counts and statuses (never document text), passes
the PII gate, and answers `{action, target, evidence_ids, explanation}`. The explanation is a short
factual statement stored on the action; no chain of thought is requested or stored.

### Phases and the transition table (state machine)

`inspect()` derives the phase from the database; `TRANSITIONS` lists the only legal actions per phase.

| Phase | Meaning | Legal actions |
|---|---|---|
| `awaiting_documents` | no current documents | `wait_for_worker` |
| `needs_reading` | a document has no job | `read_documents` |
| `reading` | jobs queued/running | `wait_for_worker`, `read_documents` |
| `needs_replacement` | a file is unusable and the owner was not asked yet | `request_alternative_extraction`, `request_document_replacement`, `route_to_officer_review` |
| `waiting_for_owner` | unreadable file, replacement requested | `wait_for_worker`, `route_to_officer_review` |
| `ready_for_investigation` | case results missing or stale | `run_investigation` |
| `needs_human` | privacy block | `route_to_officer_review` (mode `human_review_required`) |
| `ready_for_report` | results current, report not refreshed | `prepare_case_report` |
| `ready_for_assignment` | no officer | `assign_officer` |
| `pending_assignment` | no eligible officer yet | `wait_for_worker`, `assign_officer` |
| `ready_for_review` | assigned, not yet routed | `route_to_officer_review` |
| `in_officer_review` | with the officer | `complete`, `wait_for_worker` |
| `completed` | decided | `complete` |

### Tool allow-list (the only things the supervisor can do)

`read_documents` (enqueue missing jobs) · `request_alternative_extraction` (one bounded re-read of
one document: its extraction is superseded and its job re-queued with an `alt_extraction` hint) ·
`run_investigation` (re-queue exactly one job; extractions are reused so only case-level stages
re-run) · `prepare_case_report` (verifies the briefing and calls `finai.ai.report.refresh_case_report`
if that module exists) · `assign_officer` (Assignment service) · `request_document_replacement`
(Communication agent) · `route_to_officer_review` · `wait_for_worker` · `complete`.
No filesystem access, no shell, no free-form arguments: targets are document ids validated against
this application's stored records.

### Execution modes (recorded on every action)

| mode | meaning |
|---|---|
| `model` | a genuine model proposed this action and it passed validation |
| `deterministic` | rule code chose it. If a model was configured, `fallback_reason` says why (`model_error`, `invalid_output`, `unknown_tool`, `transition_not_allowed`, `fabricated_evidence`, `invalid_target`, `not_authorised`, `privacy_gate`) |
| `sample` | the deployment's AI mode is `sample`: the offline policy planner ran; no model was asked |
| `unavailable` | used for assignment/communication results when a model was required and not reachable |
| `human_review_required` | the action hands the case to a person (privacy block, manager override, escalation) |

Sample or fallback output is never labelled `model`.

### Failure handling

* **Bounded:** `max_iterations` (12) per run; per-step timeout (30 s); per-action `max_attempts` (2);
  per-run `retry_budget` (3). Exhaustion → run `escalated`, case routed to a person.
* **Idempotent:** same state + same action never executes twice; ticking a finished run adds no rows.
* **Crash recovery:** runs hold a lease; a dead holder's lease expires, the next tick marks its
  `running` action `interrupted` and retries it (attempt 2). Tools are themselves idempotent
  (job enqueue by sha256, assignment compare-and-set, communication unique subject key).
* **Worker crash:** existing job leases (`docs/ai-pipeline.md`); supervisor simply waits while a job
  is in flight.
* **Prompt injection:** document text never enters a prompt; tool args come only from validated ids.

## Replacement handling

`POST /api/applications/{id}/documents/{doc}/replace` (`finai/ai/replacement.py`): old file kept and
marked superseded (`document_versions`), its extraction superseded, case-level results marked
`stale_replaced` (kept for history), **one** new job queued, owner + assigned officer notified,
supervisor run restarted. When the new job finishes the worker reuses every other document's
extraction (idempotent by sha256 + pipeline version) and recomputes only case-level stages.

## Assignment policy

Default policy dict (overridable by the `assignment_policy` system setting, JSON, known keys only):

```
strategy: least_loaded            tie_break: oldest_last_assigned
default_max_open: 15              sla_hours: 48 (service deadline = created_at + sla)
complex_doc_count: 6              complex_weight: 2   complex_prefers_level: credit_officer
branch_rule: match_if_case_has_branch      assignable_levels: credit_officer, junior_reviewer
```

Inputs: officer active + availability (`available|busy|away`), branch/team, open caseload, case
complexity (document count, check flags; never personal attributes), deadline. Auditors are never
assigned. The model sees an **anonymised** candidate list (`C1…` with workload numbers) and may pick
one with an explanation; the backend re-validates the pick inside the lock. Atomicity: decision and
`UPDATE applications SET assigned_officer_id=? WHERE id=? AND assigned_officer_id IS NULL` run inside
`db.tx("assignment")` (Postgres advisory lock / SQLite connection lock): a case is never assigned
twice and an officer never exceeds capacity. No eligible officer → `case_assignments.state =
pending_assignment`; retried from the worker loop, on availability change, and by
`POST /api/manager/ops/assignments/retry`. Manager override: mandatory reason, preserves prior
state in `assignment_events`, audited in the hash chain. Officers keep case-level authorisation:
`can_see`, original-document viewing and the supervisor endpoints require the assigned officer.

## Communication policy

| Kind | Disposition |
|---|---|
| `status_update` | auto-published |
| `replacement_request` for one named document, reason in the closed owner-safe catalogue | auto-published |
| `replacement_request` with any other reason, `clarification_request`, `adverse_notice`, `decision_notice` | draft for an officer |

All text passes `client_safe`, the no-promise rule and the PII leak check; a model may rephrase only
inside the template and only if the result still passes every gate and keeps the document label.
`communication_log` records disposition, creator (`agent:communication`), generation mode, template.

## Roles

Product roles: `owner`, `officer`, `manager`. See `docs/roles-migration.md`.

## Data model (migration `20261222000001_agentic_supervisor.sql`, mirrored for SQLite)

`supervisor_runs`, `agent_actions`, `officer_profiles`, `case_assignments`, `assignment_events`,
`communication_log`, `notifications`, `role_migrations`, `recommendation_overrides`,
`document_versions`, plus nullable `documents.superseded_at`, `documents.replaces_document_id`.
RLS enabled, no policies (server-only).

## Configuration

`FINAI_AGENTIC=1` (default on from the environment; off for bare `Settings()`) enables the upload
hook and the worker-loop supervisor. `FINAI_DECISION_PROVIDER=ollama`, `FINAI_OLLAMA_URL`
(default `http://localhost:11434`, localhost only unless `FINAI_OLLAMA_ALLOW_REMOTE=1`),
`FINAI_OLLAMA_MODEL` select a local model. The manager's AI-mode switch still applies: in `sample`
mode no model is called.
