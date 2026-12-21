# AI and OCR implementation and test report

Branch `feat/ai-ocr-pipeline` (local only, not pushed). Date 2026-12-21. Synthetic data only. Nothing deployed, no paid API used, no production setting changed, no migration applied outside disposable local databases.

Branch contents: the pipeline (`0a29d99`), merge of `origin/main` (navigation, hardening, rate limiting, digest fix) with no conflicts, merge of the eval framework (`claude/ai-agents-eval-a140dc`, two trivial conflicts resolved to the stricter `OUTCOME_LANGUAGE` version) and merge of the OCR fixtures (`claude/ai-extraction-6d910a`, one `pyproject.toml` conflict resolved by combining both extras). The eval code was reviewed first: offline, file reads and an `httpx.MockTransport` only.

## What is real now

| Capability | Status |
|---|---|
| Digital PDF text extraction, no OCR | Real |
| OCR of scanned PDFs and images (RapidOCR, on CPU) | Real, run on synthetic scans (accuracy below) |
| Per-page decision on mixed PDFs; rotation, deskew, contrast, bounded resolution | Real |
| Document classification, financial table rows, typed extraction with evidence ids and uncertainty | Real, rule-based |
| Safety: type/size/page/pixel limits, corrupt, password-protected, PDF active content | Real |
| Privacy: mask before store, pseudonyms, egress gate, Presidio + Indian recognisers | Real (Presidio verified with spaCy `en_core_web_sm`) |
| Durable queue (idempotent, atomic claim, fenced leases, retries, crash recovery) | Real, SQLite and Postgres (`SKIP LOCKED`) |
| Deterministic checks and six-value verification vocabulary | Real |
| Evidence-grounded Investigator and officer briefing | Real code path; **model answers not verified against a genuine model** |
| MCP evidence tools with trusted principal | Real |
| Officer corrections keeping the original, manager health, owner progress | Real (API + UI) |

## What is still simulated or not done

- **No genuine model was available.** No Ollama, no provider key (paid use not authorised). Verified instead with a scripted OpenAI-compatible server over real HTTP and mocked Anthropic transport. That proves transport, JSON validation, labelling (`completed_local`), failures and privacy of the prompt. It does not prove answer quality.
- With no provider configured the pipeline reports `rule_based` / `model_unavailable`. It never presents sample output as live. `--sample` output is labelled SAMPLE.
- Mock registry results are synthetic and labelled so. Nothing is externally verified.
- Hindi and Gujarati OCR: untested (needs Tesseract and language data; not installed).
- Docker image: **not built**: Docker and WSL are not installed here. Substitute check: a clean venv installed only from `worker/requirements.txt` plus the package imports all worker modules (Python 3.12.10). Tesseract apt packages, spaCy model download in the image and the non-root user are untested.
- Docling not used (multi-GB). Signature/photo/QR/barcode detection not implemented.
- Real-world scans (phone photos, handwriting, stamps) untested; accuracy below is machine print only.

## Test results (exact)

| Suite | Result |
|---|---|
| Full Python suite after merges | 429 passed, 3 skipped, 0 failed (7m36s) |
| New after that run: `test_ocr_accuracy.py` (4), `test_http_provider.py` (4) | 8 passed |
| Ruff check and format check | clean (130 files) |
| Frontend `tsc -b` and `vite build` | passed |
| Playwright (Chromium, merged specs incl. 390/768/1280 nav) | 13 passed |
| Postgres (disposable `pgserver`): all migrations applied, new one re-applied | idempotent; RLS on for 5 new tables; 0 policies; unique key for idempotent jobs present; claim/fencing tests pass |

The 3 skipped tests: `test_hindi_gujarati_printed_text[hi]`, `[gu]` and `test_no_temp_files_left_by_tesseract`. All need the Tesseract binary with `hin`/`guj` data. Not run.

Coverage of your list: 1-9 `test_docread.py`, `test_extract_checks.py`; 10 and 12-14 `test_privacy.py`, `test_investigator.py`, `test_http_provider.py`; 11 `test_privacy.py`, `test_investigator.py`; 15-19 `test_jobs.py`, `test_jobs_postgres.py`, `test_worker.py`; 20-22 `test_worker.py`, `test_mcp_tools.py`; 23-25 existing `test_google_auth.py`, `test_sessions.py`, `test_auth_profile.py`; 26 `test_workflow.py` (replace after request) plus `test_worker.py` replacement; 27-29 Playwright; 30 `test_worker.py` (audit chain verifies). Not added: dedicated layout tests for the new React panels.

## Real OCR accuracy (RapidOCR via our reader, synthetic scans from the fixtures session)

Value-exact (share of ground-truth values found verbatim): PNG clean 0.900, image-only PDF clean 0.924, PNG skewed 0.971, PDF skewed 0.938 (5 documents each). Docling's earlier run (their `docs/ocr-accuracy.md`) saw similar levels. Misses are not repaired: the grounding rule drops or flags them.

## Demonstration

`worker/demo.py` uploads a digital PDF, a rotated scanned PNG and a scanned PDF; each upload returns at once; the worker runs real OCR; the owner sees per-file states; the officer view shows fields with uncertainty, evidence ids, checks and `investigator=model_unavailable (rule_based)`. No decision is made.

## Migration requirements

`supabase/migrations/20261221120000_ai_pipeline.sql`: additive and idempotent, creates `processing_jobs`, `document_extractions`, `field_corrections`, `worker_heartbeats`, `ai_case_results`, all RLS-on with no policies. Apply to **staging first**; production needs your approval. No existing data is touched. Rollback: unset `FINAI_AI_PIPELINE`; tables may stay or be dropped.

## Worker hosting

One Python 3.12 container or process (`worker/Dockerfile`), 2-4 GB RAM for OCR, plus 8+ GB for a local 7B model. It needs outbound access to Supabase only (and to a provider only if enabled). Free on your own machine; an always-on host is about USD 5-25/month (indicative, not purchased). Secrets are injected at runtime: `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY`, `SUPABASE_DB_URL`. Use a least-privilege DB role for the worker in production (not done here).

## Environment variables

`FINAI_AI_PIPELINE`, `FINAI_DEMO_MODE`, `FINAI_REAL_KYC_ALLOWED`, `FINAI_AI_EXTERNAL`, `FINAI_LLM_PROVIDER`, `FINAI_LLM_BASE_URL`, `FINAI_LLM_MODEL`, `FINAI_LLM_KEY`, `ANTHROPIC_API_KEY`, `FINAI_CLAUDE_MODEL`, `FINAI_LIVE_TASKS`, `FINAI_OCR_ENGINE`, `FINAI_OCR_LANGS`, `FINAI_MAX_PAGES`, `FINAI_PRESIDIO`. Details and defaults (all off) in `docs/ai-pipeline.md`.

## Expected costs

OCR, Presidio, spaCy, Tesseract, local Ollama: free. Hosted model (not enabled): roughly USD 0.05-0.25 per case at Sonnet-class pricing (see `docs/ai-implementation-plan.md`; verify current prices). Worker hosting as above. Supabase: existing project.

## Provider-dependent tests still to run

1. Investigator and Case Partner against a genuine model (Ollama locally, or a provider you authorise), on synthetic data: JSON validity rate, citation validity, refusal of embedded instructions.
2. Hindi/Gujarati OCR with Tesseract language data.
3. Docker image build and a containerised worker run.

## Owner-only tasks

Approve and apply the migration to staging, then production. Approve any provider, key and spend. Decide worker hosting. Compliance sign-off before `FINAI_REAL_KYC_ALLOWED=1` (`docs/compliance-readiness.md`). Pin the base image digest. Manager Google 2-Step Verification. Review before pushing or deploying anything.
