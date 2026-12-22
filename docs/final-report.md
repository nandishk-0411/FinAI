# KYCBOT agentic platform: consolidated delivery report

Branch `feat/agentic-kyc` (includes `origin/main` `82cd504`). **Local only: nothing pushed, deployed,
applied to Supabase, or paid for.** Synthetic data only.

## Verdict

The redesigned platform works end to end locally: real document reading, real Gemini reasoning on
synthetic data, three portals, and a person recording every decision. It is **not yet a hosted
website**: the worker image has never been built, no host is chosen and the migrations are applied
nowhere except disposable local databases.

## Test results

| Check | Result |
|---|---|
| Full backend suite on the final code (`pytest`, Docling and OCR included) | **777 passed, 0 failed, 2 skipped, 1 expected failure** (18 min) |
| Skipped | the two real-model Ollama tests (Ollama is not installed, by choice) |
| Expected failure | Gujarati through Docling + Tesseract (measured as poor, see `ocr-benchmark.md`) |
| Playwright, all specs, merged tree | 21 passed |
| Playwright agentic scenario with `E2E_PARSER=docling` (separate worker, image-only scans) | 7 passed; uploads answered in 94 ms and 112 ms while reading continued |
| Migrations on disposable local Postgres (`tests/test_migrations_postgres.py`) | 5 passed: fresh install, re-apply, upgrade from `82cd504` with data kept, row level security, whole workflow |
| Worker as a real separate process | upload 0.2 s with no worker; killed mid-read, restarted, finished on attempt 2; officer assigned; audit chain verified |
| `tsc`, production build, `ruff` | pass |
| Live Gemini journey (run by the demo session through the API, **before** the last damaged-file fix) | 27 of 27 calls succeeded with `gemini-3.5-flash-lite` |

Not tested: a browser click-through with Gemini on, the Docker build, any hosted or Supabase
environment, accessibility audit.

## Architecture

```
React portals ── FastAPI (Vercel) ── Supabase Postgres + private storage
                      │                         │
                      └── durable job queue ◄───┘
                                  │
          worker (separate host): Docling / OCR → privacy gate → checks → Supervisor
                                  │
          finai.egress: the only way out to a model (deny unless allowed or loopback)
```

Upload only stores the file and queues a job. The worker reads it, masks identifiers before storing
text, runs the checks, asks the Investigator, builds the briefing and report, and assigns an officer.

## Integrated in this round

| Component | Where | Source |
|---|---|---|
| One model-egress gate | `egress.py` | new |
| Gemini provider; one setting drives every agent | `ai/llm.py`, `agents/decision.py` | new |
| Approval gate on current evidence | `ai/decision_gate.py`, `api/pd.py`, officer UI | new |
| Free-text identifier detector | `pii.py` | new |
| Redaction must be re-read before serving | `ai/masked_view.py` | from `feat/ai-ocr-pipeline` |
| Copilot through the MCP gateway; invented citations and verdicts rejected | `mcp_server.py`, `ai/copilot.py` | from `feat/ai-ocr-pipeline` |
| Honest unavailability, automatic resume | `ai/worker.py`, `ai/llm.py`, agents | new |
| Assigned-only officer visibility | `applications.py` | new |
| Grounded chatbot and Case Partner, line-level citations, demo start script | `fix/demo-blockers` | demo session |

`feat/ai-ocr-pipeline` was not merged; it stays as a backup (`backup/ai-ocr-pipeline`).

## What the AI really does, and what is fixed code

| Part | Behaviour |
|---|---|
| Reading (Docling, RapidOCR, Tesseract) | genuine local models |
| Field checks, GSTIN/PAN, invoice maths, decision gate, assignment rules, state machine | deterministic code, on purpose |
| Investigator, Case Partner, copilot, chatbot, summaries, message wording | Gemini when configured; otherwise labelled rules or "unavailable" |
| Supervisor | a model chooses only among the actions legal in the current phase |
| Official registry verification | not connected; shown as not verified |

**The workflow is still mostly fixed.** The Supervisor has a real choice mainly when a document reads
badly (re-read with another reader, ask the owner, or escalate) and while waiting. Most phases allow
exactly one action. It should be described as bounded orchestration, not free-form agency. It has no
approve or reject action.

## Security fixes

* Legacy agents (Investigator, Case Partner, customer chatbot) could call a hosted model with external
  AI off. All model traffic now passes one gate; tests capture real network requests for every agent.
* An officer could approve despite a GSTIN/PAN mismatch or changed documents. Checks are recomputed on
  current evidence; identity disagreements can never be approved; other open findings need each one
  ticked, a justification and an audit entry.
* `Ph_9876543210`, lower-case and OCR-mangled identifiers reached the model gate unmasked.
* The fallback redactor could serve a page with readable personal data. It now withholds what it
  cannot prove safe.
* A failing model could be replaced by sample text in the chatbot. It now says it is unavailable.
* A damaged file read last meant the case was never checked or assigned.
* Migration version clash with `rate_limits`, and `origin/main` was missing from the branch.

## Migrations (apply to a Supabase branch first; never yet to production)

Production `82cd504` has `0001`, `0002`, `20261220093517`, `20261221120000_rate_limits`. New, in order,
**before** the code is deployed:

1. `20261221130000_ai_pipeline.sql`
2. `20261222000001_agentic_supervisor.sql`
3. `20261222000100_agentic_views.sql`
4. `20261222000200_document_replacement_requests.sql`

All additive and re-runnable; row level security on, no policies. Do **not** also apply the
`feat/ai-ocr-pipeline` migration.

## Model configuration and the Gemini key

1. Create a key at <https://aistudio.google.com/apikey> (new keys are restricted to the Gemini API).
2. Put it in `.env` locally, or in the host's secret store for the worker and API. Never commit it,
   never put it in a `VITE_` variable.
3. Set `FINAI_LLM_PROVIDER=gemini`, `FINAI_AI_EXTERNAL=1`; optionally `FINAI_LLM_MODEL`
   (default `gemini-3.5-flash-lite`) and `FINAI_LLM_TIMEOUT` (default 120).

Free tier: Google may use and read the content, so synthetic data only. The code refuses to send to
Gemini when `FINAI_REAL_KYC_ALLOWED=1` unless `FINAI_GEMINI_BILLED=1`. Real customer documents need a
billed or self-hosted model and your compliance sign-off.

## Environment variables (names only)

* Core: `FINAI_JWT_SECRET`, `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY`, `SUPABASE_PUBLISHABLE_KEY`,
  `SUPABASE_DB_URL`, `SUPABASE_STORAGE_BUCKET`, `FINAI_GOOGLE_ONLY`, `FINAI_GOOGLE_SITE_URL`,
  `FINAI_GOOGLE_MANAGER_EMAILS`, `FINAI_GOOGLE_ALLOWED_ORIGINS`
* Workflow: `FINAI_AI_PIPELINE`, `FINAI_AGENTIC` (on unless `0`), `FINAI_REAL_KYC_ALLOWED` (leave unset),
  `FINAI_DEMO_MODE` (never with real data)
* Models: `FINAI_LLM_PROVIDER`, `FINAI_LLM_MODEL`, `FINAI_LLM_BASE_URL`, `FINAI_LLM_KEY` or
  `GEMINI_API_KEY`, `FINAI_LLM_TIMEOUT`, `FINAI_AI_EXTERNAL`
* Worker: `FINAI_PARSER`, `FINAI_OCR_LANGS`, `DOCLING_ARTIFACTS_PATH`, `FINAI_TESSDATA_DIR`

## Hosting the worker

Vercel cannot run Docling or OCR. One container from `worker/Dockerfile`, about 2 GB RAM or more, CPU
only; first document 30 to 60 s, then seconds to tens of seconds per page. Free tiers are usually too
small. The image has never been built.

## Deployment and rollback (each step needs your approval)

1. Create a Supabase branch; apply the four migrations; run the suite against it.
2. Build the worker image; run `python -m finai.ai.capabilities --check --smoke` inside it.
3. Vercel preview against the branch plus one worker; run the journey with synthetic files; confirm
   Google sign-in for all three roles and that another customer's case returns 404.
4. Back up production, apply the migrations, start the worker, promote.

Rollback: promote the previous Vercel deployment and stop the worker. Leave the new tables and columns
(additive; verified that the old code's writes still work). To switch only the AI off:
`FINAI_AGENTIC=0`, `FINAI_AI_PIPELINE=0`.

## Screenshots

[screenshots/](screenshots): owner, officer and manager portals, desktop and phone.

## Known limitations

* The approval gate recomputes checks but does not apply officer field corrections; a misread needs a
  replacement document.
* `ai/doctools.py` is tested but nothing calls it.
* Hindi and Gujarati read worse than English and go to human review.
* Identifier detection prefers over-masking (long plain numbers are masked).
* Redaction does not detect photos, signatures or handwriting.
* Officers cannot open superseded versions of a file.

## Only you can do these

Approve a Supabase branch and then production migrations; choose and pay for a worker host; decide on a
billed or self-hosted model before any real data; approve each restricted legacy officer
([roles-migration.md](roles-migration.md)); compliance sign-off; push and deploy.
