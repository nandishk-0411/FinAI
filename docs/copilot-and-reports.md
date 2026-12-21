# Officer copilot, masked viewer, consolidated KYC report

Modules: `finai/ai/copilot.py`, `report.py`, `case_status.py`, `case_facts.py`, `case_views.py`,
`masked_view.py`, `hooks.py`, `agentic_schema.py`; routes in `finai/api/case_routes.py`; migration
`supabase/migrations/20261222000100_agentic_views.sql` (not applied to production; SQLite tables
are created by `agentic_schema.ensure_schema`).

**Copilot.** A tool loop over `ai.llm` transports (`FINAI_LLM_PROVIDER`, `FINAI_AI_EXTERNAL` for
non-local models). Tools are a closed read-only set bound to the route's case id; the model can
neither name a case nor call anything else. Document text is data: instruction-like lines are
excluded from tool results. Citations are validated against evidence ids in this case's current
extractions; fabricated ones are dropped and flagged. Mode is `model`, `deterministic` (no model
configured: keyword-routed tools), `sample` or `unavailable` (model failed; plain search shown).

**Masked viewer.** Officers get a rasterised, image-only derivative. If
`finai.ai.redact_derivative.make_redacted_derivative` exists it is used; otherwise the local
fallback paints over text-layer matches (Aadhaar, phone, email, non-business PAN, labelled names)
and OCR lines flagged by the shield; pages with unknown positions or rotation are withheld
whole. Cached per document version in `derivative_cache`.

**Replacement.** `POST .../documents/{doc}/replace` stores the new file, snapshots a masked summary
of the old one in `document_replacements`, retires the old object and calls
`hooks.on_document_replaced(app_id, new_doc_id, svc=svc)` once (default: enqueue; extra handlers via
`hooks.add_replacement_handler`).

**Report.** Deterministic assembly of stored facts plus a labelled, validated model narrative.
Nothing is externally verified in this build and the report says so.
