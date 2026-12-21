# AI and OCR pipeline (free, local-first)

Status: implemented on branch `feat/ai-ocr-pipeline`; nothing deployed, nothing paid, real KYC processing **off by default**.

## Architecture

```mermaid
flowchart LR
  O[Owner browser] -->|upload| API[FastAPI on Vercel]
  API -->|store| ST[(Private Supabase Storage)]
  API -->|enqueue, returns at once| Q[(processing_jobs\nSupabase Postgres)]
  W[AI worker container\nOCR + pipeline] -->|claim, lease, checkpoint| Q
  W -->|read| ST
  W --> R[Reader: text layer / RapidOCR / Tesseract]
  R --> M[Mask before storing]
  M --> E[(document_extractions)]
  E --> C[Smart checks - plain Python]
  C --> P[Privacy gate: pseudonyms + egress check]
  P -->|only if allowed| L[Model transport:\nlocal Ollama / Anthropic / none]
  L --> I[Investigator: validated, evidence-grounded]
  I --> B[Officer briefing]
  B --> A[(ai_case_results)]
  A --> OF[Officer: fields, evidence, corrections, human decision]
  Q --> MG[Manager: queue health, modes]
```

Stages: Upload, Stored, Queued, Reading, Privacy Check, Smart Checking, Investigation, Case Preparation, Officer Review. Owner-facing document stages keep the existing vocabulary (`queued`, `reading`, `checking`, `ready_for_officer`, `needs_attention`, `read_failed`); the fine-grained stage is in `processing_jobs.stage` and shown through `GET /api/applications/{id}/processing`.

## What exists (files)

| Area | Files |
|---|---|
| Reader, OCR, classification, extraction | `src/finai/ai/{docread,ocr,classify,extract,fields}.py` |
| Privacy shield | `src/finai/ai/privacy.py` (reuses `agent1/shield.py`, `agent1/redact.py`) |
| Durable jobs and worker | `src/finai/ai/{jobs,worker}.py`, migration `supabase/migrations/20261221120000_ai_pipeline.sql`, SQLite mirror in `db.py` |
| Checks | `src/finai/ai/checks.py` (reuses `agent2/identifiers.py`, `smart_checker.py` helpers) |
| Investigator, briefing, model transports | `src/finai/ai/{investigator,briefing,llm}.py` |
| MCP tools | `mcp_server.py` (`get_document_evidence`, `get_verification_status`, `list_missing_documents`, `get_investigator_findings`), `mcp_client.py` (trusted principal) |
| API | `src/finai/api/ai_routes.py` |
| UI | `web/src/AiPanels.tsx` (Owner progress, Officer "AI Extraction" tab, Manager "AI Pipeline" tab) |
| Worker image | `worker/Dockerfile`, `worker/requirements.txt`, `worker/worker.env.example` |
| Live Claude Investigator/Case Partner (legacy tasks) | `agents/decision.py` (from the eval session, commit 478cc7b) |

## Switches (all default OFF)

| Variable | Meaning |
|---|---|
| `FINAI_AI_PIPELINE=1` | API enqueues uploads for the worker. Without it uploads behave exactly as before. |
| `FINAI_DEMO_MODE=1` or `FINAI_REAL_KYC_ALLOWED=1` | Worker refuses to run unless one is set. Demo mode means synthetic data only. Real KYC needs the compliance checklist signed off. |
| `FINAI_AI_EXTERNAL=1` | Sanitised evidence may go to a provider outside this machine. A local model needs no flag. |
| `FINAI_LLM_PROVIDER` | `ollama`, `openai_compat`, `anthropic`, or unset (rule-based only). |
| `FINAI_LLM_BASE_URL`, `FINAI_LLM_MODEL`, `FINAI_LLM_KEY` | OpenAI-compatible endpoint (Ollama default `http://localhost:11434/v1`). |
| `ANTHROPIC_API_KEY`, `FINAI_CLAUDE_MODEL` | Only with `FINAI_LLM_PROVIDER=anthropic`. Paid; do not set without approval. |
| `FINAI_OCR_ENGINE` | `auto` (default), `rapidocr`, `tesseract`. |
| `FINAI_OCR_LANGS` | `en`, `en,hi,gu`. Hindi and Gujarati need Tesseract language data (installed in the worker image). |
| `FINAI_MAX_PAGES` | Page limit per PDF (default 30). Size limit follows `signed_upload_max` (10 MB). |
| `FINAI_PRESIDIO=1` | Adds Presidio with custom Indian recognisers to the privacy gate. If requested but missing, the gate **blocks** instead of skipping it. |

Secrets (`SUPABASE_SERVICE_ROLE_KEY`, `SUPABASE_DB_URL`, API keys) are injected into the worker at runtime only; they are never in the repository or the browser bundle.

## Local startup (free)

```powershell
python -m venv .venv; .venv\Scripts\pip install -e ".[dev]" rapidocr-onnxruntime pypdfium2 presidio-analyzer presidio-anonymizer
.venv\Scripts\python -m spacy download en_core_web_sm
$env:FINAI_AI_PIPELINE="1"; $env:FINAI_DEMO_MODE="1"
.venv\Scripts\python -m finai.ai.worker          # separate terminal from the API
```

Docker: `docker build -f worker/Dockerfile -t kycbot-ai-worker .` then `docker run --rm --env-file worker/worker.env kycbot-ai-worker` (not built in this session: Docker is not installed on this machine; pin the base image digest first).

Free local model: install Ollama, `ollama pull qwen2.5:7b`, set `FINAI_LLM_PROVIDER=ollama FINAI_LLM_MODEL=qwen2.5:7b`. Expect slow CPU inference and weaker structured output; invalid answers are rejected and the case goes to manual review rather than being repaired.

## How the model is used (and not used)

- Deterministic checks (formats, GSTIN checksum, arithmetic, cross-document matches, completeness) run in Python before any model sees anything.
- The investigator receives sanitised evidence aliases (`E1`...), check results and missing-document names. Names/addresses are `PERSON_A`/`ADDRESS_A`; identifiers are tokens. Document text is declared untrusted; text addressed to the reader is withheld.
- Output is validated with Pydantic and then Python rejects fabricated evidence aliases, findings with no evidence, approval language, "externally verified" claims and `review_required=false`. One re-ask on invalid JSON.
- Failure never produces a made-up report: statuses are `model_unavailable`, `invalid_output`, `privacy_blocked`. Sample adapter output is `completed_sample`, shown as SAMPLE. Timeouts/HTTP errors retry via the job queue, then go to a person after 3 attempts.
- The model has no tools, no SQL, no filesystem, no network. The MCP tools are read-only views for the officer workbench and agents; the principal comes from server code (`PRINCIPAL` context variable), not from arguments.
- There is no approve/reject tool for a model. `request_officer_decision` only records a request; a signed-in officer decides in the UI.

## Operating cost estimate (before any paid activation)

| Item | Cost |
|---|---|
| RapidOCR, Tesseract, Presidio, spaCy small model, Ollama | Free (CPU/RAM only: roughly 2-4 GB RAM for the worker; local LLM 8+ GB RAM, slow without GPU) |
| Worker hosting | Free on your own machine. Always-on host about USD 5-25/month (indicative, unverified). Not purchased. |
| Supabase | Existing project. The migration adds four small tables. |
| Hosted model (optional, paid) | Roughly USD 0.05-0.25 per case at Sonnet-class pricing (see `docs/ai-implementation-plan.md`). Not enabled. |

## Deploy and rollback

1. Review the migration `20261221120000_ai_pipeline.sql` (additive, idempotent, RLS on, no policies). Apply to a **staging** project first. It was not applied anywhere by this work.
2. Merge the branch only after review. With no flags set, API behaviour is unchanged.
3. Start the worker (local or container) with `FINAI_AI_PIPELINE=1` and `FINAI_DEMO_MODE=1` for a synthetic trial.
4. Rollback: unset `FINAI_AI_PIPELINE` (uploads stop enqueuing; the worker idles). Existing rows are harmless; the tables can stay. To remove: `drop table ai_case_results, field_corrections, document_extractions, processing_jobs, worker_heartbeats;` after export if needed.
5. Vercel promotion is a separate step and needs the owner's explicit approval.

## Owner-only tasks

- Decide whether to host a worker (and where); approve any spend.
- Apply the migration to staging, then production, when satisfied.
- Compliance sign-off (see `docs/compliance-readiness.md`) before `FINAI_REAL_KYC_ALLOWED=1`.
- Pin the worker base image digest; build and scan the image.
- Choose a model provider; create keys yourself; keep `FINAI_AI_EXTERNAL` off for real data.
- Manager Google 2-Step Verification (see `docs/manager-mfa.md`).

## Known limits (honest)

- RapidOCR reads English (and Chinese). Hindi and Gujarati depend on Tesseract language data and are verified only where Tesseract exists; here the tests for them are skipped.
- Docling stays behind the old `ocr_reader.py` seam (ADR-0005): it needs multi-GB torch, so the worker uses RapidOCR/Tesseract directly. Not installed or tested.
- Signature/photo/QR/barcode detection is not implemented: only text ever goes to a model, and `redact_image_regions` can black out boxes you supply. A missing-signature check reports "not verified" from text only.
- Aadhaar numbers are masked to the last four digits at read time and never stored whole; the Aadhaar workflow needs qualified legal review before real ingestion.
- Postgres claim uses `FOR UPDATE SKIP LOCKED`; exercised by SQLite tests here and by the Postgres test where `pgserver` runs (see results).

## Agentic orchestration

The supervisor, automatic officer assignment, the Communication agent and document replacement are described in `docs/agentic-architecture.md` (endpoints: `docs/api-agentic-backend.md`).

## Docling is the primary parser (ADR-0022)

`read_document` routes PDFs and images through Docling in the worker (`FINAI_PARSER=auto`, the default), reporting `parser`, `engine`, per-page `method` (`text_layer` or `ocr`), tables (cells, header rows, page, bbox), headings, regions and key values on `ReadDocument`. The legacy reader is the fallback. Engines: RapidOCR (English) and Tesseract (English, Hindi, Gujarati), chosen by `finai.ai.engine_select` from `docs/ocr-benchmark.json`.

Agent tools: `finai.ai.doctools` (validated, no file or shell access; one bounded alternative extraction per document version) and read-only MCP tools `get_document_tables`, `get_document_quality`. Officer-safe redacted copies: `finai.ai.redact_derivative`. Startup/readiness: `python -m finai.ai.capabilities --check`. Installation, versions and resource numbers: `docs/docling-setup.md`. Accuracy: `docs/ocr-benchmark.md`. End-to-end proof: `python worker/demo_docling.py`.
