# Agentic KYC redesign: comparison of two implementations

Scope: read-only review. A = `feat/agentic-kyc` (head `a0d4270`, main checkout `C:\Users\Nandi\Documents\FinAI`).
B = `feat/ai-ocr-pipeline` (head `5b924db`, `C:\Users\Nandi\Documents\FinAI-ai`; working tree clean, no uncommitted work).
Common base `7b5a82b`. I read files via `git show` / direct reads, ran `pytest --collect-only` and `ruff check --no-cache` only.
I did not run either full suite; "tests pass" is **not** claimed for either branch by this review.
Evidence is from reading code, not from execution, unless stated.

## 1. Scoring table (1 = weak, 5 = strong)

| Criterion | A `feat/agentic-kyc` | B `feat/ai-ocr-pipeline` | Notes |
|---|---|---|---|
| Architecture | 4 | 4 | A: flat modules, one supervisor file (916 lines). B: `supervisor/` package (state / planner / tools / engine), pure `permitted()` table. B's separation is cleaner; A is more complete. |
| Genuine model integration | 4 | 4 | Both model-first with validation and labelled fallback. A uses the older `DecisionClient` seam (+ new Ollama client); B uses the newer `ai.llm.structured_call` + Transport (same seam as the rest of the AI pipeline). |
| MCP tool use | 1 | 4 | A's copilot never touches the MCP gateway (zero "mcp" hits in copilot/supervisor/routes). B's copilot reads only via `svc.gateway.call(..., principal=officer)`. |
| Security | 4 | 4 | Different strengths, see section 4. |
| Persistence / durability | 4 | 3 | A: 10 new tables incl. per-action idempotency keys, assignment event log, attempts/timeouts. B: leased runs + steps + checkpoint, fewer tables, no idempotency key per action. |
| API completeness vs requirements | 4 | 3 | A has the consolidated KYC report, role migration, backend loan removal, notifications. B lacks a report and keeps loan/forecast endpoints. |
| UI | 1 | 4 | A: no `web/` changes at all. B: OwnerDash, OfficerWorkspace, ManagerOps TSX + Playwright updates. |
| Test coverage | 4 | 3 | A: 502 collected, ~88 new tests in agentic/ + 6 ai/ files, 1 live-model test. B: 476 collected, ~47 new tests but includes a 16-step journey and HTTP provider tests. |
| Maintainability | 3 | 4 | A ~5.3k lines new src across 13 ai modules + 2 route files, hand-maintained SQLite DDL twin. B ~2.1k lines new src for the comparable scope (less scope). Both ruff-clean. |
| **Total (/45)** | **29** | **33** | B wins on integration surface (MCP, UI, seam); A wins on backend breadth. |

Scores are my judgement, not measured quantities.

## 2. Architecture

* **A.** Flat modules: `supervisor.py` (Supervisor class: claim/lease, inspect, policy_plan, model_facts, validate, plan, tick, tools), `assignment.py` (`AssignmentService`), `communication.py`, `roles.py`, `replacement.py`, `modelcall.py`, `case_status.py`, `case_facts.py`, `case_views.py`, `copilot.py`, `report.py`, `masked_view.py`. Routes in `api/ops_routes.py` (`register_agentic`, 759 lines) and `api/case_routes.py` (`register_cases`, 294 lines). SQLite DDL lives in `ai/agentic_schema.py` and `ai/views_schema.py`; Postgres twins in two migrations (`20261222000001_agentic_supervisor.sql`, `20261222000100_agentic_views.sql`).
* **B.** `ai/supervisor/` package: `state.py` (`permitted(view)` pure transition table, `MAX_STEPS=14`, `Facts` checkpoint), `planner.py` (`ModelPlanner` / `RulePlanner`), `tools.py` (`CaseTools`), `engine.py` (`Supervisor`). Routes in `api/owner_dash.py`, `officer_ws.py`, `manager_ops.py` (each a `register_*` function). Single idempotent migration `20261221130000_ai_pipeline.sql` extended.
* B reuses existing seams (Transport, `structured_call`, MCP gateway, `PrivacyGate`); A introduces parallel ones (`modelcall.ask`, `CopilotTools`, `masked_view`).
* A changes a base file's signature in `finai/agents/decision.py` (+20 lines) and `ollama_client.py`; B adds `parser.py` seam for Docling.

## 3. Genuine model integration

| Check | A | B |
|---|---|---|
| Calls configured model | `modelcall.ask(decider, task, payload)` -> `decider.complete()` / Claude `_ask` (modelcall.py:30-49); Ollama client added (`agents/ollama_client.py`, local-only unless `FINAI_OLLAMA_ALLOW_REMOTE=1`) | `ModelPlanner.choose` via `structured_call(transport, ...)` (planner.py:47-55); copilot `structured_call` (copilot.py:197) |
| Honest mode labels | `model / deterministic / sample / unavailable / human_review_required` (modelcall.py:19); sample is never relabelled as model (supervisor.py:548-550) | `source = model / rules / rules_fallback` set by planner, not model (planner.py:22); copilot mode `rule_based` or `transport.mode`; copilot text says "not a model answer" (copilot.py:166) |
| Output validation | Pydantic `ProposedAction`, then `validate()`: tool allow-list, transition table, target + evidence ids must exist (supervisor.py:498-545); rejected proposals recorded (`_record_rejected`) | `_validate(d, allowed)` against `permitted(view)` constraints (engine.py:227); copilot `_checked` rejects fabricated citations (copilot.py:53-62) |
| Fallback | Deterministic `policy_plan` labelled with `fallback_reason` | `RulePlanner` labelled `rules_fallback`; if fallback invalid, stop and route to officer (engine.py:164-167) |
| Silent sample substitution | None found | None found; `host.sample_mode` selects RulePlanner explicitly (engine.py:43) |
| Payload privacy | `pii_guard(payload)` must be identity, else `unavailable/privacy_gate` (modelcall.py:38) - only ids/counts/statuses are sent | `run_privacy_gate` blocks the model if uncertain (tools.py:208-225); copilot pseudonymises under aliases (copilot.py:81) |
| Live model test | `tests/ai/test_supervisor_live_model.py`, skipped unless `FINAI_OLLAMA_URL` set (real, unmocked) | None; provider tests (`test_http_agents.py`) go over HTTP to a local stub |

Gap in A: `modelcall.ask` catches bare `Exception` and maps everything to `model_error` (reasonable by design, but hides bugs). Gap in B: no live-model smoke test.

## 4. MCP tool use

* **A:** no MCP usage in copilot or supervisor. Copilot has its own `CopilotTools` (`search_case_evidence`, `get_document_summary`, `compare_document_versions`, `list_discrepancies`, ...) with a hard allow-list in `call()` (copilot.py:316-320), case id fixed by the route, injection-suspect text skipped (`is_injection`). Narrow and read-only, but it is a second tool layer, not the project's MCP gateway; the gateway's principal checks, rate limit and audit are bypassed.
* **B:** `gather()` calls only `get_document_evidence`, `get_verification_status`, `list_missing_documents`, `get_investigator_findings`, `search_case_memory` through `svc.gateway.call(..., principal=officer)` after `svc.get_for(officer, app_id)` (copilot.py:64-78). Read-only, case-scoped, allow-listed by the gateway; `McpBlocked` / `GateError` handled in route (officer_ws.py:324). This matches the stated requirement.

## 5. Security

| Area | A | B |
|---|---|---|
| AuthZ | `role("owner"/"officer"/"manager")` dependencies on all new routes; owner: `svc.get_for` (404 otherwise); officer: `assigned()` helper audits `case.access_denied` (case_routes.py:123-137) | `officer_only` + `assigned_case` (officer_ws.py:38-46), `owner_app` checks `owner_user_id` (owner_dash.py:54-57), `manager_only` |
| Case-level officer assignment | Assignment table + `assigned_officer_id`; compare-and-set `WHERE assigned_officer_id IS NULL` inside `db.tx("assignment")` (assignment.py:11-12, 390) | `UPDATE ... assigned_officer_id` inside advisory-locked section; availability, capacity cap, branch, continuity (applications.py:295-306) |
| Prompt injection | Document text never reaches supervisor model, only ids (supervisor.py:13-14); copilot skips `is_injection` text | `suspected_injection` fields excluded from gate input (tools.py:212); copilot evidence aliased and cited |
| PII | `pii_guard` on every model payload; replies masked via `mask(answer)` (copilot.py:437) | `PrivacyGate`; phone-after-colon bug found and fixed in B (`PHONE_LOOSE`, redact.py:19; commit 23f8b1a). **A likely still has the `Mobile:9876543210` gap** (B's reconciliation note says unchecked there; I did not verify it by test) |
| Masked derivative irreversibility | `masked_view.py`: image-only PNG, no text layer/metadata; uses stored masked OCR/text-layer boxes; withholds a page if positions unusable. Does **not** re-verify output | `redact.py`: renders page, OCR finds identifiers, paints pixels, flat PNG, **re-OCRs the result and withholds the page if anything sensitive is still readable** (fail closed). Stronger guarantee |
| Cross-case access | Case id fixed by route; 404 unless owner/assigned | Same (`get_for` before any MCP call) |
| Audit | `audit.append` on access denied, copilot, report refresh, assignment events table, `communication_log` | `audit.append` on preview, replacement, copilot, overrides; step table |
| Role privilege | `roles.py`: restricted legacy staff levels keep their permissions until a manager approves a `role_migrations` row. No silent elevation | UI-only role collapse, doc `role-migration.md`; no privilege change. Safe but no enforcement mechanism |

## 6. Persistence

| Aspect | A | B |
|---|---|---|
| New tables | officer_profiles, case_assignments, assignment_events, supervisor_runs, agent_actions, communication_log, notifications, role_migrations, recommendation_overrides, document_versions, copilot_messages, kyc_reports, document_replacements, derivative_cache | supervisor_runs, supervisor_steps, replacement_requests, officer_availability, copilot_messages, manager_overrides (+ `documents.superseded_by`) |
| Idempotency | per-action `idempotency_key`, `attempts/max_attempts/timeout_seconds` on `agent_actions` | step seq per run; fingerprint of evidence resets facts (tools.py:52) |
| Atomic assignment | compare-and-set + advisory/connection lock | advisory-locked critical section |
| Resume after crash | lease (`lease_owner/lease_expires_at`), `checkpoint_json`, `tick_due`; `SimulatedCrash` in tests/agentic/conftest.py | lease + `Facts` checkpoint (engine.py:67-91) |
| Postgres vs SQLite parity | SQLite DDL (Python) and Postgres SQL are **two hand-kept copies**; RLS enabled on new tables | one migration file, RLS enabled; SQLite schema follows existing db layer. Not independently verified for either |
| Migration numbering | `20261222...` (after B's `20261221...`) | `20261221130000_ai_pipeline.sql` (renamed to avoid clash with rate_limits) |

Both define `supervisor_runs` (different columns) and `copilot_messages` (different columns): they cannot both be applied.

## 7. API completeness vs requirements

| Requirement | A | B |
|---|---|---|
| Supervisor | Yes, `POST /api/applications/{id}/supervisor/run`, manager tick/runs | Yes, engine; run via worker |
| Auto assignment | Yes + retry, availability self-service, reassign | Yes + manager override |
| 3 roles | `roles.py` + `GET /api/roles`, migration approval flow | UI wording only |
| Owner dashboard | `/api/applications/{id}/agentic`, `/api/owner/...` (list, overview, summary, chat, report) | `/api/applications/{id}/dashboard`, versions |
| Officer workspace + copilot | inbox, workspace, masked doc, copilot, history | inbox, workspace, preview, copilot, history |
| Manager ops dashboard | `/api/manager/ops/*` (overview, jobs, runs, officers, assignments, exceptions, evaluation, decision review) | `/api/manager/operations`, overrides |
| Consolidated report | **Yes** `report.py`, versioned `kyc_reports`, officer + owner endpoints | **No** (only `build_case_report` briefing step; no endpoint) |
| Loan removal | Backend modules deleted (`forecast/`, mcp_server, smart_checker trimmed), tests adjusted | UI only; backend endpoints kept behind `legacy_only` (app.py:639) |
| Replacement flow | `replacement.py` + communication agent + owner replace route delegating to single flow | `replacement_requests` + version chain + officer request route |

## 8. UI status

A: nothing in `web/` (no component for owner dashboard, officer workspace, manager ops). B: `OwnerDash.tsx`, `OfficerWorkspace.tsx`, `ManagerOps.tsx`, `api.ts`, updated `Layout`/`Officer`/`Manager`/`Owner`, `web/e2e/workflow.spec.ts` (B reports 14 Playwright tests; I did not run them).

## 9. Test coverage

* `pytest --collect-only -q -p no:cacheprovider` (PYTHONDONTWRITEBYTECODE=1): **A 502 tests, B 476 tests**.
* A new/changed tests: `tests/agentic/` (test_supervisor 14, ops 9, assignment 9, replacement_and_comms 5, ollama_client 4, roles 2) + `tests/ai/` case_status 12, case_views 9, copilot 11, report 5, masked_view 5, live-model 1. Model mocked via `FakeModel` tagged `mocked_model`; one real-model test that skips without Ollama; crash/resume simulated.
* B new tests: supervisor 12, auto_assign 9, officer_workspace 8, redact 5, owner_dashboard 4, manager_ops 2, http_agents 2, kyc_only 2, parser_seam 2, e2e_journey 1 (16-step), plus `test_shared_ratelimit.py`. Supervisor uses a scripted `Script` transport (mock); `test_http_agents` hits an HTTP stub (more real).
* Neither branch has a test of real cross-branch behaviour; neither exercises Postgres in CI by default (A has `test_jobs_postgres.py` carried from base).
* Skipped tests: see the separate skipped-test investigation; not covered here.

## 10. Maintainability

* Size of new source: A ~5.3k lines (13 ai modules + 2 route files), B ~2.1k lines (supervisor pkg + copilot + redact + 3 route files). Counts via `wc -l` on the listed files only.
* Ruff: both `All checks passed!` (src and tests, `--no-cache`).
* A duplicates concepts already present (own tool layer instead of MCP; own `modelcall` instead of `ai.llm`; own masked derivative instead of `redact_derivative`). B reuses existing seams.
* A's SQLite/Postgres DDL twin is a drift risk. B's route files are smaller and domain-named.

## 11. Recommendation

**Retain B (`feat/ai-ocr-pipeline`) as the base.** Reasons: it is the only one with a working UI, uses MCP properly for the copilot, reuses the existing `ai.llm` transport and privacy gate, has the stronger redaction (re-OCR fail-closed), and is smaller and easier to maintain.

**Incorporate from A (as separate, reviewed ports, not a blind merge):**
1. `src/finai/ai/report.py` + `kyc_reports` table + `GET .../report` routes: B has no consolidated report. Re-point it at B's `ai_case_results`/extractions.
2. `src/finai/ai/roles.py` (`role_migrations`, `decide_migration`, `CAPABILITIES`) + `GET /api/roles`: only way to enforce "no silent elevation" of legacy staff levels.
3. Backend loan/forecast removal: delete `finai/forecast/`, forecast routes (`app.py` lines ~639-652), `mcp_server` and `smart_checker` loan pieces as in A commit `18221d2`, plus test adjustments.
4. `communication.py` policy (auto-publish vs draft), `notifications`, `communication_log`: B's owner messaging lacks this gating.
5. `agent_actions` idempotency columns (`idempotency_key`, `attempts`, `timeout_seconds`, rejected-proposal records) as an extension of B's `supervisor_steps`.
6. `ops_routes` metrics functions (`job_metrics`, `worker_metrics`, `evaluation_metrics`, `decision_review`) into B's `manager_ops.py` as needed.
7. `agents/ollama_client.py` (local-only guard) and `tests/ai/test_supervisor_live_model.py`: adapt to B's Transport seam.
8. `tests/agentic/test_supervisor.py` crash/resume and injection scenarios, ported against B's engine.

**Do not port:** A's `supervisor.py`, `copilot.py` (non-MCP), `masked_view.py`, `replacement.py`, `assignment.py` (B has equivalents; keep one each), `agentic_schema.py`, A's two migrations.

**Conflicts needing the user's decision:**
* Whether to enforce role privilege migration (A) or keep UI-only roles (B).
* Whether loan/forecast endpoints are deleted outright or kept behind `legacy_only`.
* Whether `supervisor_runs`/`copilot_messages` schemas follow B (recommended); anyone with A's tables applied needs a data note.
* If Docling `redact_derivative` (separate track) lands, which of `redact.py` and it is the single redactor.

**Plan:** (1) tag A head `a0d4270` as backup; (2) branch from B head; (3) port 1, 3, 2 in that order, each with its tests rewritten against B fixtures; (4) port 4, 5, 6; (5) add live-model test (7); (6) add Postgres migration test; (7) run the full suite and Playwright once; (8) check A-side `Mobile:9876543210` regex gap is irrelevant after the port.

Caveats: not executed; scores are judgement; I did not verify Postgres parity or UI behaviour in either tree.
