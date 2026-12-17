# Security & Compliance Checklist (the `TODO(security-pass)` list)

Scope: what must be true before KYCBOT touches a real bank's packets. Today the app is a **synthetic-data demo, localhost only** (ADR-0008). Each item says what exists, what is missing, and where the code seam is.
RBI paragraph numbers are from the *Reserve Bank of India (Commercial Banks – Know Your Customer) Directions, 2025* (see the map in [01-products.md](01-products.md)). Retention and DPDP points marked **(confirm)** need a lawyer's read before they go in a bank contract.

## 1. Login and roles
| Need | Today | To do |
|---|---|---|
| Real sign-in (SSO/OIDC from the bank, MFA, short sessions, lockout) | `DemoAuthProvider` accepts `CLIENT-DEMO-NN` / `OFFICER-DEMO-NN` ids, no password (`api/auth.py`) | Implement `AuthProvider` against the bank's IdP; delete `POST /api/auth/dev-login` |
| Roles enforced on the server, not the UI | `client` vs `officer` checked per endpoint; client payload is a closed model (`api/views.py`) | Add Ops Head and Lender roles (see `01-products.md`); deny by default; tests per role per endpoint |
| Packet ownership | Client access is checked against the packet owner's session label (`api/app.py`) | Scope by branch and institution as well, not just one session label |
| Maker-checker | Officer decision is one step | A second person confirms Approve; the author cannot confirm their own decision |
| Human-only approval | No approve tool in MCP; HARD_FAIL cannot be approved (ADR-0011) | Keep; add MCP authentication so tool calls carry an identity |
| Legal basis | RBI para 13: the bank must not outsource the *decision* on KYC compliance | Keep the officer as the only decider; contract says "advisory only" (`decision.md`) |

## 2. Encrypted storage, retention, DPDP
| Need | Today | To do |
|---|---|---|
| Encryption at rest (originals, sanitized packets, audit log) | In-memory stores and plain files under the out dir (`api/store.py`) | Encrypt files with a key from the bank's KMS/HSM; database with TDE; keys never in the repo or `.env` committed |
| Encryption in transit | Plain HTTP on localhost | TLS everywhere; no CORS beyond the bank's web origin |
| Data location | Agent 1 sends redacted text to an external LLM (ADR-0001 accepts names unmasked) | Bank may require India-only processing or a local model for the signatory field (ADR-0001 fix); document sub-processors **(confirm)** |
| Retention: KYC records | Not implemented | RBI para 50(2): keep identification and address records at least **5 years after the relationship ends**; para 50(1): transaction records 5 years from the transaction. Bank owns the records; KYCBOT keeps them only as long as the bank's policy says |
| Retention: our working copies | Not implemented | Delete uploaded originals and OCR text once the bank has the case record, unless the bank instructs otherwise. DPDP Act 2023 requires erasure when the purpose ends, **unless a law requires retention** (RBI para 50 is such a law) **(confirm)** |
| DPDP roles | Not documented | Bank = data fiduciary, KYCBOT = data processor under a written contract; breach notice to the bank; purpose limited to KYC pre-check; access/erasure requests routed via the bank **(confirm)** |
| Minimise PII | Aadhaar, personal PAN, phone, email redacted before any LLM call; outbound gate re-scans every payload (ADR-0004, ADR-0012) | Keep. Gap: the gate is pattern-based, so it cannot catch names or addresses |
| Secrets | `.env` hygiene in `04-engineering.md` | Rotate keys; no keys in logs, URLs or payloads |

## 3. Safer uploads
Today: extension allowlist, size limit, `demo_ack` flag, synthetic-data check on text files (ADR-0008). Image/PDF uploads cannot be scanned before OCR.

- [ ] Check file type by content (magic bytes), not only extension or the client's MIME header.
- [ ] Malware scan (ClamAV or the bank's scanner) before OCR; quarantine on a hit.
- [ ] PDF hardening: refuse encrypted PDFs, JavaScript, embedded files and launch actions; cap page count.
- [ ] Image limits: maximum pixels (decompression bombs), strip EXIF/GPS.
- [ ] Run OCR in a sandbox (no network, CPU/memory/time limits).
- [ ] Store under server-generated names; never use the client's file name for a path (the citation endpoint already accepts only a bare name inside the packet folder).
- [ ] Per-user rate limit and total quota.
- [ ] Keep the prompt-injection defence: document text is delimited data, no tools, suspected pages flagged (`03-architecture.md`).

## 4. Permanent audit log
Today: officer decisions are append-only **in memory**, lost on restart, not tamper-evident (`Officer.tsx` says so). MCP `request_officer_decision` requests are also in memory.

- [ ] Persist every event to an append-only store: login, upload, each agent run, each view of an original (citation open), each decision and its reason, each MCP request.
- [ ] Each entry: time (UTC), actor id and role, action, packet id, rule ids touched, result. **No raw PII** (same rule as the outbound gate: categories and JSON paths only).
- [ ] Tamper evidence: hash-chain the entries (each stores the hash of the previous one) and anchor the latest hash somewhere the app cannot write (the bank's SIEM or a signed daily file).
- [ ] No update or delete path in code or database permissions. Audit entries outlive the working copies in section 2; keep them at least as long as the bank's KYC retention (RBI para 50) **(confirm)**.
- [ ] Reasons: UI minimum is 10 characters, API only 1. Make the API enforce 10. RBI para 18 requires the officer to record the reason for a rejection.
- [ ] Export (JSON/PDF) for auditors and RBI inspections.
- [ ] Test: edit one stored entry and show the chain check fails.

## 5. Before any real pilot
- [ ] Close sections 1 to 4, then remove `TODO(security-pass)` markers one by one (`grep -rn "security-pass" src web`).
- [ ] Bank infosec review and a penetration test of the API and the MCP server.
- [ ] Remove the "demo only" banner and the localhost-only CORS rule only after the above.
