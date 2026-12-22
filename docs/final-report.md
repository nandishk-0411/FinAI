# KYCBOT agentic platform: final report

Branch `feat/agentic-kyc`. Local only: nothing pushed, deployed, or applied to production. Synthetic data only.

## Verdict

The redesigned platform works end to end on synthetic data, including with Docling reading scanned files.
**It is not yet an AI-driven system in production terms: no genuine language or decision model has ever run.**
Every "agent decision" in the runs below came from deterministic rules or the sample planner. The only genuine
machine-learning execution is Docling, RapidOCR and Tesseract reading documents.

## Test results

| Check | Result |
|---|---|
| Backend suite (`pytest`) | 658 passed, 0 failed, 2 skipped, 1 expected failure (commit `0082164`) |
| Playwright, all specs (legacy reader, thread worker) | 20 passed (commit `0082164`) |
| Playwright scenario with `E2E_PARSER=docling` (separate worker process, image-only scans) | 7 passed; uploads answered in 116 ms and 100 ms while reading continued in the background |
| `ruff check` | clean |

Skipped: the two real-model tests (no Ollama available). Expected failure: one Gujarati case through Docling + Tesseract.
Not tested at all: the Postgres path, the Docker build, a production-like deployment, accessibility audit, UI unit tests.
The Docling scenario ran at commit `81afbff`; later commits changed only a test and one owner progress flag.

## What is genuine, deterministic, sample or mocked

| Part | In the runs above |
|---|---|
| Document reading (Docling, RapidOCR, Tesseract) | **Genuine models**, CPU, offline |
| Field checks, GSTIN/PAN, invoice maths, stage tracking, decision gates | Deterministic rules |
| Supervisor, assignment and message wording | `sample` or `deterministic`; no model asked |
| Investigator, briefing, copilot answers, summaries | Deterministic / sample |
| Model behaviour in unit tests (bad output, unknown tool, fabricated citation) | **Mocked** transports |
| Official registry verification | Not connected; the UI says "Not yet verified" |

The UI labels the mode on screen (see the manager overview: AI model 0, Sample mode 11).

## Architecture

```
React portals ── FastAPI (Vercel) ── Supabase Postgres + private storage
                      │                         │
                      └── durable job queue ◄───┘
                                  │
                   worker (separate host): Docling / OCR → checks → Supervisor
```

Upload only stores the file and queues a job. The worker reads it, runs checks and ticks the Supervisor.
A person records every decision.

### Agents and tools

* **Supervisor** (`ai/supervisor.py`): a state machine chooses among `read_documents`,
  `request_alternative_extraction`, `run_investigation`, `prepare_case_report`, `assign_officer`,
  `request_document_replacement`, `route_to_officer_review`, `wait_for_worker`, `complete`. A model may only
  propose one of the actions legal in the current phase; it is validated before running. 12 iterations,
  30 s per step, 2 attempts per action, leases, idempotency keys, crash resume. Most phases allow exactly one
  action, so this is bounded orchestration, not free-form agency.
* **Assignment** (`ai/assignment.py`): workload, availability and capacity; no protected characteristics;
  pending and retried when nobody is free; manager override needs a reason.
* **Communication** (`ai/communication.py`): owner-safe templates; a model may only rephrase inside them.
* **Officer copilot** (`ai/copilot.py`): read-only, one case: evidence search, document summary, version
  comparison, discrepancies, missing requirements, history, investigator recommendation; answers cite evidence.
* **Report** (`ai/report.py`): versioned KYC report with separate owner and officer views.
* **Masked viewer** (`ai/masked_view.py`): server-made image with identifiers painted out; fails closed.

Details: [agentic-architecture.md](agentic-architecture.md), [copilot-and-reports.md](copilot-and-reports.md),
[ai-pipeline.md](ai-pipeline.md), [docling-setup.md](docling-setup.md), [ocr-benchmark.md](ocr-benchmark.md).

## The three portals

Screenshots come from the Playwright run (legacy reader, synthetic data).

| Business Owner | KYC Officer | Manager |
|---|---|---|
| ![owner](screenshots/owner-application-desktop.png) | ![officer](screenshots/officer-case-desktop.png) | ![manager](screenshots/manager-overview-desktop.png) |

More, including phone widths, in [screenshots/](screenshots).

## Model integrations

There are two separate switches. **Both must be set** for a real model to drive every agent.

| Used by | Setting |
|---|---|
| Supervisor, assignment, communication | `FINAI_DECISION_PROVIDER` (`ollama`, `claude`, `jev`, `clef`, `local`) |
| Investigator, briefing, copilot | `FINAI_LLM_PROVIDER`, `FINAI_LLM_MODEL`, `FINAI_LLM_BASE_URL` |

Anything that leaves the machine also needs `FINAI_AI_EXTERNAL=1`. When a model is configured but fails, the
result is labelled `unavailable` or `deterministic`; it is never replaced silently with sample output.

To get the first genuine run locally: install Ollama (needs your approval), `ollama pull qwen2.5:7b`, set both
providers to `ollama`, set `FINAI_OLLAMA_URL`, run the two skipped tests.

## Environment variables (no values)

* Core: `FINAI_JWT_SECRET`, `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY`, `SUPABASE_PUBLISHABLE_KEY`,
  `SUPABASE_DB_URL`, `SUPABASE_STORAGE_BUCKET`, `FINAI_GOOGLE_ONLY`, `FINAI_GOOGLE_SITE_URL`,
  `FINAI_GOOGLE_MANAGER_EMAILS`, `FINAI_GOOGLE_ALLOWED_ORIGINS`
* Workflow: `FINAI_AI_PIPELINE`, `FINAI_AGENTIC` (**on unless set to 0**), `FINAI_REAL_KYC_ALLOWED` (leave unset),
  `FINAI_DEMO_MODE` (never on real data)
* Models: the table above plus `ANTHROPIC_API_KEY`, `FINAI_LLM_KEY`, `FINAI_AI_EXTERNAL`
* Worker: `FINAI_PARSER`, `FINAI_OCR_LANGS`, `FINAI_OCR_ENGINE`, `DOCLING_ARTIFACTS_PATH`,
  `FINAI_TESSDATA_DIR`, `FINAI_PRESIDIO`

## Migrations (none applied to production)

Apply in this order, **before** deploying the code (queries filter on `documents.superseded_at`):

1. `20261221120000_ai_pipeline.sql`
2. `20261222000001_agentic_supervisor.sql`
3. `20261222000100_agentic_views.sql`
4. `20261222000200_document_replacement_requests.sql`

Confirm first that `0001`, `0002` and `20261220093517_google_identities` are already applied. The four new files
contain no drop, truncate or delete statement and enable row-level security on the new tables. They have only
been exercised through the SQLite twin schema, so **run them on a disposable Postgres or Supabase branch first**.
`feat/ai-ocr-pipeline` has a conflicting migration (`20261221130000`): do not apply both.

## Worker

Vercel cannot run Docling or OCR, so reading needs a separate host (about 2 GB RAM, CPU is enough; first file
about 30 s, then 10 to 25 s per scanned page). `worker/Dockerfile` and `worker/worker.env.example` are written
but **the image has not been built**. Hosting it may cost money and needs your approval.
Without a running worker, uploads stay "Queued" and the Supervisor does not advance.

## Deployment plan

Each step needs your approval.

1. Create a Supabase branch; apply the four migrations; run the suite and Playwright against it.
2. Build the worker image; run `python -m finai.ai.capabilities --check --smoke` inside it.
3. Deploy a Vercel preview with `FINAI_AI_PIPELINE=1` against the branch, plus one worker. Run the scenario with
   synthetic files. Confirm Google sign-in for all three roles and that another customer's case returns 404.
4. Back up production. Apply the migrations. Start the worker. Promote the preview.

**Rollback:** promote the previous Vercel deployment and stop the worker. Leave the new tables and columns in
place (additive). If only the AI behaviour is wrong, set `FINAI_AGENTIC=0` and `FINAI_AI_PIPELINE=0`.
Jobs queued meanwhile remain and are processed when the worker restarts. Documents replaced under the new code
would show both versions to the old code, which ignores `superseded_at`.

## Known limitations

Security and correctness:
* Officers who are active can still see **unassigned** cases through the legacy `can_see` path.
* The local fallback redactor does not re-read its own output to prove nothing readable is left.
* The copilot uses its own tool class, not the MCP gateway, so the gateway's audit and rate limit do not cover it.
* The GSTIN/PAN approval block depends on the pipeline having run; a stale result does not block.
* PAN detection now also masks look-alike strings glued to other text; over-masking is possible.

Not wired or not finished:
* `ai/doctools.py` (narrow Docling tools) is tested but **nothing in the pipeline calls it**.
* `request_alternative_extraction` sends a hint the worker does not read, so the re-read may be identical.
* `/analyze` still runs OCR inside the API process; the masked image is also generated in the request and is slow.
* Officers cannot open superseded versions of a file.
* Hindi and Gujarati are weaker than English and are routed to human review.
* Officer screens reuse some owner wording ("your other documents").

## Decisions for you

1. **Which implementation to keep.** Both sessions now suggest this branch as the base. Items worth porting from
   `feat/ai-ocr-pipeline` (its `docs/agentic-reconciliation.md`): re-read every redacted page before serving it,
   copilot reads through the MCP gateway, reject invented citations and verdicts, its concurrency and journey
   tests. My earlier review, [agentic-comparison.md](agentic-comparison.md), favoured theirs, before this branch
   had its UI and Docling work.
2. Install Ollama for the first genuine model run.
3. Approve a Supabase branch to test the migrations.
4. Choose a worker host.
5. Restricted legacy officers: approve or reject each through [roles-migration.md](roles-migration.md).
6. Loan endpoints now return 410 and no data was deleted ([loan-deprecation.md](loan-deprecation.md)).

Open pull requests 66 and 67 are not included.
