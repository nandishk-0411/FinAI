# 03 Architecture: Spec-Driven Development on Claude

## Implemented today
```
web/ (React, Vite :5173)  --fetch + X-Demo-Session-->  FastAPI (src/finai/api, :8000)
                                                        └─ run_pipeline: Agent 1 → Agent 2 → Agent 3
```
- `web/src/api.ts` is the only network layer. `useOnline` pings `/openapi.json` every 5s and the shell shows an offline banner.
- Endpoints used: `POST /api/auth/dev-login`, `POST /api/packets/upload`, `GET /api/client/packets/{id}`, `GET /api/officer/packets`, `GET /api/officer/packets/{id}`, `POST /api/officer/packets/{id}/decision`.
- Client portal consumes the closed `ClientView`; the officer portal consumes `officer_view` (documents with citations, PII counts, ledger, case brief, decisions).
- The client has no "list my packets" endpoint, so its last packet id and update history live in `localStorage` per demo id.
- Monthly sales range (TimesFM 2.5): the chart slot is wired but empty; no backend field carries the series yet.
- CORS allows only `127.0.0.1`/`localhost` on 5173 and 4173 (ADR-0008 caveats apply).
- Agents 1-3 run in-process on upload via `finai.pipeline.run_pipeline`; the officer view returns documents, PII counts, ledger, case brief and decisions.
- Gates in code today: upload allowlist/size/synthetic check, redaction, Agent 3 citation gate, HARD_FAIL cannot be approved.

## Not built yet (`TODO(security-pass)` / planned)
FastMCP server and `get_forecast_range`; TimesFM 2.5 check inside Agent 2; persistent, tamper-evident audit store; officer authentication (ADR-0008); source-file viewer endpoint.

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
