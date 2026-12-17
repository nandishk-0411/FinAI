# 03 Architecture: Spec-Driven Development on Claude

## Implemented today
```
web/ (React, Vite :5173)  --fetch + X-Demo-Session-->  FastAPI (src/finai/api, :8000)
                                                        └─ run_pipeline: Agent 1 → Agent 2 → Agent 3
```
- `web/src/api.ts` is the only network layer. `useOnline` pings `/openapi.json` every 5s and the shell shows an offline banner.
- Endpoints: `POST /api/auth/dev-login`, `POST /api/packets/upload`, `GET /api/client/packets/{id}`, `GET /api/officer/packets`, `GET /api/officer/packets/{id}`, `GET /api/officer/packets/{id}/citation` (redacted excerpt), `GET /api/officer/packets/{id}/forecast`, `GET /api/officer/forecasts`, `POST /api/officer/packets/{id}/decision`.
- **Outbound gate** (`finai/gates.py`, ADR-0012): every client/officer payload passes `output_gate` in `api/app.py`: strings with an Aadhaar, phone, email or a PAN outside the packet's business PANs are replaced by a `WITHHELD` marker and logged by category and JSON path only; impossible numbers fail with a 500. Applies to the REST API and the MCP tools.
- **Seed** (`api/seed.py`): `default_app` runs the six fixtures through the pipeline at startup unless `FINAI_SEED_SYNTHETIC=0`; `create_app(seed=False)` is the default, so tests start empty.
- **Citation snippet** (`api/citation.py`): file name must be a bare name directly inside the packet folder; text goes through Agent 1's redactor and a re-scan before leaving; PDFs/images without a text layer return 422.
- **Forecast seam** (`finai/forecast/`): `TurnoverForecaster` protocol; `SeasonalNaiveBand` (labelled `baseline_fallback`) is the default; `TimesFMForecaster` is lazy and runs only if `timesfm` is installed AND `FINAI_TIMESFM=1` (it downloads ~1.6 GB of weights). Series: `data/synthetic_forecasts/*.csv` (30 months; the last 6 are the declared figures under review), mapped to packets by `mapping.json`.
- **MCP server** (`finai/mcp_server.py`, FastMCP, stdio): `list_packets`, `get_packet_summary`, `verify_gstin_checksum`, `lookup_mock_registry`, `get_forecast_summary` (read-only) and `request_officer_decision` (request-only, 10 to 1000 character reason, records a `PENDING_HUMAN_REVIEW` request; cannot approve).
- Client portal consumes the closed `ClientView`; the officer portal consumes `officer_view` (documents with citations, PII counts, ledger, case brief, decisions).
- The client has no "list my packets" endpoint, so its last packet id and update history live in `localStorage` per demo id.
- Monthly sales range: the chart renders the forecast endpoint and shows which method produced it.
- CORS allows only `127.0.0.1`/`localhost` on 5173 and 4173 (ADR-0008 caveats apply).
- Agents 1-3 run in-process on upload via `finai.pipeline.run_pipeline`; the officer view returns documents, PII counts, ledger, case brief and decisions.
- Gates in code today: upload allowlist/size/synthetic check, redaction, Agent 3 citation gate, HARD_FAIL cannot be approved.

## Not built yet (`TODO(security-pass)` / planned)
Real authentication/RBAC, encrypted-at-rest storage, upload malware and MIME hardening, persistent tamper-evident audit store (all `TODO(security-pass)`, ADR-0008); TimesFM 2.5 weights (adapter written, never run here); forecast flags feeding the Agent 2 ledger as SOFT_FLAG; MCP authentication and a persisted request log; a PDF/image text layer for citation snippets.

## Blueprint design (target)
## End to end
```
Website UI
  -> FastAPI / FastMCP server (read-only tools + gates)
     -> Agent 1  Intake & PII Guard            (extract, redact, cite)
     -> Agent 2  Deterministic Rule & Registry Verifier
                 + TimesFM 2.5 monthly sales/GST range check
     -> Agent 3  Cited Case-Brief Reconciler   (writes brief; no verdicts)
  -> Officer sign-off (human only)
```

| Stage | Responsibility |
|---|---|
| Agent 1 | Local redaction, fail-closed re-scan, extraction with citations, grounding. Extractive only (ADR-0003). Output: sanitized packet. |
| Agent 2 | Pure-Python rules: GSTIN checksum, PAN/GSTIN consistency, expiry, missing documents, cross-document name/address matching, registry lookups. TimesFM 2.5 gives a forecast range for monthly sales/GST turnover; outside range = `SOFT_FLAG`. Sole judge. |
| Agent 3 | LLM that composes a case brief from Agent 2 findings only; every sentence cites a finding id. Cannot add findings. |

## MCP tool cards
| Tool | Class | Notes |
|---|---|---|
| `list_packets` | read-only | queue metadata |
| `get_sanitized_packet` | read-only | no raw PII |
| `get_findings` | read-only | Agent 2 output with citations |
| `get_forecast_range` | read-only | TimesFM band for a series |
| `get_case_brief` | read-only | Agent 3 output |
| `request_rescan` | **human-gated** | needs officer session + reason |
| `approve_case` / `reject_case` | **human-gated** | UI-only, never exposed to an LLM client (ADR-0006) |

## Gates (enforced in code, not prompts)
- **Input gate:** schema validation, file type allowlist, size limits, redaction + re-scan before any LLM call.
- **Output gate:** Pydantic schema on every agent output; Agent 3 output rejected if any sentence lacks a valid finding citation; PII re-scan on everything sent to the browser.

## Prompt-injection defence
Document text reaches the model only as delimited data, no tools, structured output only. Instruction-like phrases flag the page `SUSPECTED_INJECTION` (not stripped). Values capped at 300 chars. Agent 3 has no write tools. Approval cannot be reached by any model.

## Checklist
- [x] Sanitized packet, findings and case-brief schemas exist
- [ ] Forecast range schema, TimesFM spec, FastMCP signatures
- [ ] Officer auth and audit log (ADR-0008 seam)
- [ ] Threat model for injection and PII leakage
