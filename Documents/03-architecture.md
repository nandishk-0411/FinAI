# 03 Architecture: Spec-Driven Development on Claude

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
- [ ] Define JSON schemas: sanitized packet (exists), findings, forecast range, case brief
- [ ] Specify Agent 2 rule list with RBI Directions paragraph per rule
- [ ] Specify TimesFM check: context window, horizon, quantile band, min history months
- [ ] Specify FastMCP tool signatures and the gate layer
- [ ] Specify officer auth and audit log for gated actions
- [ ] Threat model for prompt injection and PII leakage
