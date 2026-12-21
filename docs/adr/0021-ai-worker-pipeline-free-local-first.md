# 0021. AI and OCR run in a separate worker, free and local first

Status: accepted (implementation on `feat/ai-ocr-pipeline`, not deployed).

Context. The API runs on Vercel, whose bundle must stay light (ADR-0005). Real extraction needs OCR engines and optionally a model. The owner wants no paid services and no real customer data until compliance review.

Decision.
1. Uploads only enqueue a row in `processing_jobs` (Supabase Postgres, SQLite offline). A separate worker (`python -m finai.ai.worker`, `worker/Dockerfile`) claims jobs atomically (`FOR UPDATE SKIP LOCKED`), holds a renewable fenced lease, checkpoints each stage and retries up to three times before a person takes over. No new queue product.
2. Free engines: pypdf text layer first, RapidOCR (ONNX) or Tesseract for scans (Tesseract carries Hindi and Gujarati). Docling stays behind the old seam because of its multi-GB dependency.
3. Extracted text is masked (ADR-0012 policy) before it is stored. Anything that may reach a model is rebuilt from typed fields into per-case pseudonyms and evidence aliases and re-scanned by an egress gate; uncertainty blocks the call and routes the case to a person.
4. Deterministic checks use a six-value vocabulary (format checked, information matched, externally verified, not verified, discrepancy found, unable to read). `externally_verified` is unreachable until an authorised source exists. The mock registry is always labelled synthetic.
5. The investigator is a validated, evidence-grounded explainer over a provider-neutral transport (local OpenAI-compatible, Anthropic, or none). Failures are explicit statuses, never a silent sample. Sample output is labelled `completed_sample`.
6. Real processing needs `FINAI_AI_PIPELINE=1` and (`FINAI_DEMO_MODE=1` or `FINAI_REAL_KYC_ALLOWED=1`); hosted providers additionally need `FINAI_AI_EXTERNAL=1`.

Consequences. The FastAPI backend and the Edge Function decision are untouched. A person decides every case. Compliance remains open (`docs/compliance-readiness.md`).
