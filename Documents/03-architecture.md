# 03 Architecture: PannaDesk

## PannaDesk today (ADR-0014 to 0017)
```
web/ (React SPA)  --/api, Bearer JWT-->  FastAPI (src/finai/api: app.py + pd.py)
   Zone 1 front door                      |- auth: Argon2id, JWT, email OTP, TOTP, invite codes, roles
   Zone 2 owner | officer | manager       |- ApplicationService (applications.py)
                                          |    upload -> validate -> private vault
                                          |    analyze:
                                          |      Reader (AI) -> Privacy Shield -> Smart Checker (no AI)
                                          |      -> Investigator -> Case Partner (RAG) -> Reply Assistant
                                          |- McpGateway (fastmcp.Client) -> FastMCP server, Gate 1 / Gate 2, mcp_traces
                                          |- AuditLog (hash chain)
                                          '- Database: Supabase Postgres (+pgvector) | SQLite offline
                                             Storage: private bucket pannadesk-documents | local vault
```
- **Smart Checker** (`smart_checker.py`): GSTIN/PAN checks, invoice maths, expiry, registry match, sales-trend range. Sole source of the overall verdict. No model.
- **Agents** reach data only through the live MCP gateway. **Gate 1** validates inputs (ids, enums, 10 to 1000 char reason, no APPROVE on HARD_FAIL); **Gate 2** withholds personal data and unsupported numbers. Every call lands in `mcp_traces` (ADR-0016).
- **Decision engine** (`agents/decision.py`): `sample` (default), Jev, Clef, local Laya/Strands stub; typed `Choice` / `Score` / `Noul`; falls back to sample on error (ADR-0015).
- **Case memory**: `case_memory_chunks`, 384-dim vectors, pgvector on Postgres, always filtered by `business_key`.
- **RBAC**: owner, officer (junior_reviewer, credit_officer, auditor), manager; officer codes are manager-issued and expiring (ADR-0017).
- **Key routes**: `/api/applications` (+ `/documents`, `/analyze`, `/chat`), `/api/officer/applications/{id}/{override,decision,snippet,forecast,safety}`, `/api/officer/mcp/{invoke,traces}`, `/api/manager/{invite-codes,staff,system,audit}`, `/api/health` (reports database and storage kind).
- **Hosting**: Vercel serves `web/dist` and `api/index.py` (FastAPI); `/api/*` rewrites to the function, everything else to the SPA.

## Earlier implementation notes (packet checker, still in the repo)

## Implemented today
```
web/ (React, Vite :5173) --/api proxy, Bearer JWT--> FastAPI (src/finai/api, :8000)
                                                      ├─ finai/auth: users (SQLite), Argon2id, JWT, email OTP, TOTP
                                                      ├─ run_pipeline: Agent 1 → Agent 2 → Agent 3
                                                      ├─ finai/db.py: SQLite (users, packets, decisions, documents)
                                                      └─ finai/storage: DocumentStorage (local | supabase)
```
- `web/src/api.ts` is the only network layer. `useOnline` pings `/api/health` every 5s; Vite proxies `/api` to FastAPI (`FINAI_API` overrides the target), so the browser is same-origin and needs no CORS in dev and the shell shows an offline banner.
- Endpoints: `POST /api/auth/{register,login,verify,resend-otp}`, `GET /api/auth/config`, `GET|PATCH /api/profile`, `POST /api/profile/password`, `POST /api/profile/2fa/{setup,enable,disable}`, `POST|GET /api/client/packets`, `GET /api/client/packets/{id}[/files/{name}]`, `GET /api/officer/packets[/{id}[/citation|/forecast]]`, `POST /api/officer/packets/{id}/decision`. Every `/api/officer/*` route needs a valid JWT with `role == officer`; every `/api/client/*` route needs `role == client` and filters to the caller's own packets (another user's id returns 404).
- **Auth** (`finai/auth`, ADR-0013): `UserRepository` protocol with a SQLite implementation; Argon2id via `pwdlib`; 30 minute access JWT (`pyjwt`, HS256). Sign-in is a small state machine: password, then optional email OTP (`FINAI_EMAIL_OTP=1`), then TOTP if the user enabled it; each step is carried by a short-lived `mfa` challenge token. OTPs are HMAC-hashed, single-use, 10 minutes, 5 attempts. Without SMTP the code is written to the server console and the API only returns a `dev_note`.
- **Storage** (`finai/storage`, ADR-0013): `DocumentStorage` with `local` (`data/uploads/<owner_user_id>/<packet_id>/<file>`, git-ignored) and `supabase` (private bucket, service-role key, server-proxied download). The `documents` table links every file to `owner_user_id` and `packet_id`. Packets and officer decisions are in SQLite too, so everything survives a restart.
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
