# 06 Decisions: Architecture Decision Records

ADR-0014 to 0018 describe KYCBOT (0018 restores the KYCBOT name after the short PannaDesk rename). ADR-0009 (Glass Iris) is superseded by the KYCBOT design in `02-design.md`.

ADR files live in `docs/adr/`. Add the next free number as a new file; never edit an accepted ADR, supersede it.

| ADR | Decision |
|---|---|
| 0001 | Authorized signatory names go to the external LLM unmasked (DPDP risk accepted). |
| 0002 | Ungrounded extracted values are dropped; page marked UNREADABLE_NEEDS_RESCAN. |
| 0003 | Agent 1 only extracts; Agent 2 is the sole judge. |
| 0004 | Redaction failure withholds only that Document; packet becomes NEEDS_ATTENTION. |
| 0005 | Docling OCR behind a reader interface. |
| 0006 | Synthetic PAN 4th letter mismatch is a SOFT_FLAG. |
| 0007 | Agent 3 citation gate in Python. |
| 0008 | Temporary demo auth and in-memory storage seam (`TODO(security-pass)`). |
| 0009 | Glass Iris web UI: CSS/SVG orb, one `--u` scale, colour reserved for the four verdicts. |
| 0010 | TimesFM 2.5 (Apache 2.0) over 3.0 (non-commercial). Carried from the blueprint branch. |
| 0011 | Read-only MCP tools, code-enforced gates, human-only approval. Carried from the blueprint branch. |
| 0012 | Zero raw PII in browser payloads; inspect originals via citations. Carried from the blueprint branch. |

**Renumbering:** the blueprint branch wrote its ADR-0005 to 0007 before this branch used those numbers for Docling, the PAN soft flag and the citation gate. They are now 0010 to 0012.

| ADR | Implemented | Deferred (`TODO(security-pass)` or later) |
|---|---|---|
| 0010 | `TurnoverForecaster` seam, lazy TimesFM 2.5 adapter, `forecast` extra pin, labelled baseline in use | Adapter never run (weights not downloaded); licence text not re-verified; forecast not yet a ledger SOFT_FLAG |
| 0011 | FastMCP server with read-only tools, a request-only decision tool, input and output gates, no approve/reject tool | MCP authentication; persisted, tamper-evident request and audit log; maker-checker |
| 0012 | Outbound PII gate on all client/officer payloads and MCP outputs; redacted citation excerpts for JSON/text | Excerpts for PDF/image sources; response re-scan is pattern based, so it cannot catch names or addresses |

| 0013 | Banking-portal redesign; Argon2id + JWT accounts; optional email OTP and TOTP; `DocumentStorage` local/supabase seam; SQLite persistence | Rate limits, CSRF/cookie transport, token revocation, encrypted secrets, production SMTP, Supabase Postgres repositories, live Supabase run |

| 0014 | Rebrand to KYCBOT; non-AI Smart Checker separate from four AI agents. |
| 0015 | Swappable decision engine (sample, Jev, Clef, local Laya/Strands) and pgvector case memory. |
| 0016 | Live `fastmcp.Client` gateway; Gate 1 and Gate 2 traced in `mcp_traces`. |
| 0017 | Supabase Postgres and private vault; Argon2/JWT/OTP/2FA; manager RBAC and login codes. |
| 0018 | Restore the KYCBOT name; desktop-style workspace shell with side rails and a centred window. |
| 0019 | Live Claude for the Reply Assistant only; gates and sample fallback stay. |

**ADR-0013** (`docs/adr/0013-banking-portal-auth-storage.md`) supersedes the glass theme of ADR-0009 and the demo-id resolver of ADR-0008. Context, decision and consequences are in that file.

## Checklist
- [ ] ADR for the product question (checker vs hand-run review)
- [x] Original-file viewer: redacted excerpt endpoint (ADR-0012)
- [ ] Re-verify the TimesFM licence text and link it in 0010
