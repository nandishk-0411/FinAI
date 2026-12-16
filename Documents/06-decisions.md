# 06 Decisions: Architecture Decision Records

ADR files live in `docs/adr/` (0001-0004 are on `feat/agent-1-intake-pii-guard`). ADR-0005 to 0007 are written in full below; move them to `docs/adr/` as separate files when the branches meet.

## Existing ADRs
| ADR | Decision |
|---|---|
| 0001 | Authorized signatory names go to the external LLM unmasked (Agent 2 needs exact name matching; DPDP risk accepted, revisit if a bank requires local-only). |
| 0002 | Any extracted value not found in its cited text is dropped; the page is marked UNREADABLE_NEEDS_RESCAN. |
| 0003 | Agent 1 only extracts; Agent 2 is the sole judge. |
| 0004 | A redaction failure withholds only that Document; packet becomes NEEDS_ATTENTION, which Agent 2 must treat as not clean. |

## ADR-0005: TimesFM 2.5 (Apache 2.0) over TimesFM 3.0 (non-commercial)
**Status:** Accepted
**Context:** The sales/GST range check needs a pretrained time-series forecaster. KYCBOT is a commercial B2B product. TimesFM 2.5 is released under Apache 2.0; TimesFM 3.0 is licensed for non-commercial use only (verify current terms before release).
**Decision:** Use TimesFM 2.5 through `timesfm[torch]==2.0.2`, pinned. Do not adopt 3.0 unless its licence permits commercial use.
**Consequences:** We accept possibly lower forecast accuracy for a clean commercial licence. Forecasts are advisory (`SOFT_FLAG` only). Re-check licences on every upgrade.

## ADR-0006: Read-only FastMCP tools, code-enforced gates, human-only final approval
**Status:** Accepted
**Context:** LLM agents can be steered by hostile document text. A bank cannot let a model approve or reject a customer.
**Decision:** Every MCP tool exposed to a model is read-only. Input and output gates (schema validation, redaction re-scan, citation checks) are enforced in code, not in prompts. `approve_case`, `reject_case` and `request_rescan` exist only behind the officer-authenticated UI, require a reason, and are audit-logged (maker-checker).
**Consequences:** Agents cannot cause side effects; every state change has a named human. More plumbing: a separate human-action API and audit log.

## ADR-0007: Zero raw PII in browser payloads; inspect originals via citations
**Status:** Accepted
**Context:** The UI runs in the browser; anything in its payloads can leak via logs, caches, extensions or screenshots.
**Decision:** API responses carry only the sanitized packet, findings and citations. Raw Aadhaar, personal PAN, phone and email never leave the redaction boundary. To check a value, the officer opens the original through a citation (file, page, line or JSON pointer) in a controlled local viewer.
**Consequences:** Officers need access to original files separately; the viewer design is an open task. Output gate re-scans every response for PII patterns.

## Adding future ADRs
1. Take the next free number (check `docs/adr/` and open PRs; announce it in chat).
2. Create `docs/adr/NNNN-short-title.md`: title, Status, Context, Decision, Consequences.
3. Never edit an accepted ADR; supersede it with a new one and mark the old `Superseded by NNNN`.
4. Add a row to the table above in the same PR.

## Checklist
- [ ] Move ADR-0005 to 0007 into `docs/adr/` files
- [ ] ADR for the product question (checker vs hand-run review)
- [ ] ADR for the original-file viewer
- [ ] Re-verify TimesFM licence text and link it in ADR-0005
