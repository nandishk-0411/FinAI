# FinAI

> **KYCBOT** is the product name (a short-lived "PannaDesk" rename was reversed, ADR-0018). The Python package stays `finai`.

## Working on the UI

Teammates: start with [docs/ui-dev-setup.md](docs/ui-dev-setup.md) (one command, synthetic data, no keys).

## KYCBOT at a glance

A fair paper-review desk for small-business onboarding and loan pre-checks. Business owners upload papers; bank officers review them with a plain-Python **Smart Checker** (no AI) and four AI helpers (**Reader**, **Investigator**, **Case Partner**, **Reply Assistant**) that reach data only through a live FastMCP gateway with Gate 1 / Gate 2 checkpoints. A branch manager issues officer login codes and controls access. Humans decide; software never approves.

- Front end `web/` (React, Vite): 8-slide 3D front door plus owner, officer and manager workspaces.
- Back end `src/finai/api` (FastAPI): Supabase Postgres + private Storage, or SQLite and a local vault when `SUPABASE_URL` is unset.
- Docs: `Documents/README.md`; decisions `docs/adr/` (0014 to 0017 cover KYCBOT); interactive wireframes `Documents/design/wireframes/kycbot-blueprint.html`.
- Deploy: `vercel.json` + `api/index.py` (see `Documents/04-engineering.md`). Demo data is synthetic only.


AI-assisted compliance tooling for Indian financial institutions. Our first product is a **branch KYB onboarding checker**: a workbench that helps bank and NBFC officers verify small-business customers against official registries, with every flag traceable to its source record and the RBI KYC Directions paragraph it fails.

> Status: working demo (synthetic data only). Accounts with optional 2FA, three agents (intake and PII guard, registry verifier, case brief), a FastAPI backend, a read-only MCP server and a React web app with client and officer portals. Not production-ready: see [Security notes](#security-notes).

## Why this exists

RBI's November 2025 KYC Directions require regulated entities to verify PAN and GSTIN at the issuing authority and to collect specific documents for each type of business (sole proprietorship, company, partnership and so on). RBI penalises lapses in this area, for example the IDFC First Bank penalty of ₹38.60 lakh for customer due diligence failures on proprietorship current accounts. Branch officers today reconcile these documents and registry records largely by hand.

## First product: KYB onboarding checker (idea 1A)

**Input:** PAN card, GST and Udyam certificates, incorporation certificate or partnership deed, utility bill, and application-form fields.

**Processing**
- OCR the fields from the uploaded documents.
- Pull GSTIN status, PAN, Udyam and MCA master data through a licensed pay-per-use API (for example Cashfree or Surepass).
- Reconcile legal name, trade name, constitution, address, PAN and directors across sources.
- Run the per-constitution document checklist (KYC Directions paras 31-35) and beneficial-owner thresholds (10% for companies, 15% for unincorporated entities).

**Output**
- A mismatch report where each flag links to its source record, a timestamp and the RBI paragraph it relates to.
- Approve, reject or request-documents actions, with a mandatory reason (maker-checker).
- An immutable audit log and PDF/JSON export.

**Out of scope for the MVP:** video KYC, AML and sanctions screening (to be done with a partner), core-banking integration, CKYCR upload.

**Target:** a working pilot in 8-12 weeks (our estimate), using test GSTINs and sample documents.

## Who it is for

In order of pilot priority:
1. Urban co-operative banks.
2. NBFCs onboarding MSME borrowers.
3. Small finance banks.
4. KYB API vendors, as a white-label channel.

## Ideas considered

| | 1A KYB onboarding checker | 1B AML alert review | 1C Invoice-financing verifier |
|---|---|---|---|
| Score (max 30) | **21** | 18 | 17 |
| Main strength | Every registry is reachable through paid APIs | Biggest pain and regulatory pressure | Strong regulatory tailwind (TReDS) |
| Main blocker | Incumbents could copy the officer screen | Needs a bank's own transaction data | Few buyers; MonetaGo already serves all TReDS platforms |

1A was chosen as the first build because it is the only idea where every data dependency is reachable today without a bank data-sharing agreement or a consent flow. An alternative analysis favoured 1C; the reasons it did not change the decision are in the research report. 1B (AML) is the likely second product once there is a bank design partner.

## Key risks

1. Incumbents (Signzy, HyperVerge, IDfy, Perfios) already hold the data pipes and bank contracts.
2. Per-check pricing is unpublished, so our revenue estimates are assumptions.
3. Bank procurement and infosec review can stall pilots.
4. KYC rules differ by institution type; NBFC and co-operative bank rules are not yet checked.
5. Some regulatory tailwinds are still draft or have unconfirmed dates.

## Research

The full market and competitor analysis (scoring, sizing, comparables and unverified items) is in the "FinAI idea research" report dated 11 Dec 2026. Figures marked as estimates or assumptions there are ours and are not verified.

## Architecture

| Part | Where | What it does |
|---|---|---|
| Agent 1 | `src/finai/agent1/` | Reads documents (Docling OCR behind a reader interface), masks PII, extracts fields with grounding checks |
| Agent 2 | `src/finai/agent2/` | Verifies GSTIN/PAN format and checksum against a mock registry and reconciles names |
| Agent 3 | `src/finai/agent3/` | Writes the cited case brief; a Python citation gate drops ungrounded claims |
| API | `src/finai/api/`, `src/finai/auth/` | FastAPI: accounts (Argon2, JWT, optional email OTP and TOTP), client uploads, officer review, decisions |
| Forecast | `src/finai/forecast/` | Monthly turnover range for GST anomaly flags (TimesFM 2.5 when installed, otherwise a labelled baseline) |
| MCP server | `src/finai/mcp_server.py` | Read-only tools; approvals stay human-gated |
| Web app | `web/` | React, Vite and Tailwind: sign-in, client portal, officer queue and workbench |

Decisions are recorded in `docs/adr/`; terms are in `GLOSSARY.md`; design docs are in `Documents/`.

## Quick start

```bash
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -e ".[dev,api,mcp]"
FINAI_DEMO_MODE=1 uvicorn finai.api.app:default_app --factory --port 8000

cd web && npm install && npm run dev                # http://127.0.0.1:5173, proxies /api to :8000
```

In demo mode a Bank Officer account can be created with the invite code `OFFICER-INVITE-DEV`; any client can sign up freely. Upload only synthetic files (see `data/synthetic_packets/`).

If port 5173 or 8000 is taken, set `FINAI_API=http://127.0.0.1:PORT` for Vite and pass `--port` to both servers.

### Configuration

| Variable | Purpose |
|---|---|
| `FINAI_DEMO_MODE=1` | Demo banner and dev officer invite code |
| `FINAI_SEED_SYNTHETIC` | `1` (default) preloads the six synthetic sample packets; set `0` to start empty |
| `FINAI_JWT_SECRET` | Token signing key. Required on any deployment. Locally, if unset, a key is generated once and kept in `data/.jwt_secret` (gitignored) so restarts keep you signed in; on Vercel a random per-instance key is used with a warning and every cold start signs users out |
| `FINAI_OFFICER_INVITE` | Invite code needed to create Bank Officer accounts |
| `FINAI_EMAIL_OTP=1` | Require an emailed code at sign-in (configure `SMTP_*`) |
| `FINAI_DB_PATH`, `FINAI_UPLOADS_DIR` | SQLite file and upload folder (default under `data/`, git-ignored) |
| `STORAGE_BACKEND=supabase` | Store documents in Supabase (`SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY`) |

Settings are read from the environment or a root `.env` file.

## Vercel deployment

The repository root is the Vercel project root. The FastAPI preset uses `main.py`, and the build script in `pyproject.toml` installs and builds the existing React app in `web/dist`. The portal and `/api/*` use the same origin.

**Demo only:** the function filesystem is read-only except for temporary storage, so Vercel defaults the SQLite database and uploads to instance-local temporary paths. Accounts, uploads and decisions can disappear on cold starts or be unavailable in other instances. Configure a stable `FINAI_JWT_SECRET` through Vercel's environment variables and a private officer invite if needed; durable shared database/storage and security review are required before real customer data. OCR and TimesFM remain optional and are not installed by the Vercel build.

## Development

```bash
ruff check . && ruff format --check . && pytest
cd web && npm run build        # typecheck + production build
```

CI (`.github/workflows/ci.yml`) runs the same Python and web checks on every pull request.

## Security notes

- Sign-in is limited to 5 failed attempts per email per 15 minutes and 30 auth requests per minute per IP. Limits are in memory, per process.
- The browser only ever receives masked placeholders, never raw PII (ADR-0012).
- Officer decisions need a reason of at least 10 characters, enforced by the API, and a `HARD_FAIL` cannot be approved.
- Still open (`TODO(security-pass)` in `src/finai/auth/service.py`): CSRF and cookie transport if tokens move out of the Authorization header; shared rate-limit store for multi-worker deployments.

## Build log

### Step: Domain model grilling for KYCBOT (grill-with-docs), 15 Dec 2026

**Context:** Before this step, the issue tracker was set up as local markdown under `.scratch/<feature>/`, with the default five triage labels, recorded in `CLAUDE.md` and `docs/agents/`. The session then moved to manual permission mode and switched the model to `claude-haiku-5-5`.

**What Claude Code did:** Loaded the `grilling` and `domain-modeling` skills, read `decision.md`, and asked the first round of five design questions (Q1 to Q5). Q6 onward is waiting on the answers to Q1 and Q4.

**Questions raised (all unanswered):**
- Q1: Is a **Packet** the full document set for one application?
- Q2: Is a **Mismatch** a cross-document disagreement with citations, with "missing" and "expired" as separate **Finding** kinds?
- Q3: Are the **Branch Officer**, **Ops Head** and **Lender** three distinct roles?
- Q4: Should "clean" and "verified" be banned, with **No Mismatch Found** scoped to named Checks?
- Q5: Does the **CKYCR Deadline** belong to the application, with us only reporting how much is left?

**Files created or modified:**
- `README.md`: this section added. Existing content is unchanged.
- No `GLOSSARY.md` or ADRs yet. `GLOSSARY.md` gets created when the first term is resolved, which has not happened.

**Key decisions:** None are settled yet. Each question above carries a recommended answer, which becomes a decision only once the user confirms it.

**Open issue found:** `decision.md` describes a hand-run review of redacted MSME packets (the "KYCBOT" offer). The README describes a KYB onboarding checker (idea 1A). The two may be different products or one may replace the other. This needs an answer before the glossary is written.

### Step 1: Agent 1 Branch & Synthetic MSME Test Packets, 15 Dec 2026

**Context:** Agent 1 (intake and PII guard) needs test data before any code is written. All test data for KYCBOT must be 100% synthetic, with no real person's or company's details and no real government ID numbers.

**What Claude Code did:**
- Created and switched to branch `feat/agent-1-intake-pii-guard` from `main`.
- Confirmed that `.env` is listed in `.gitignore` (line 6). The file's contents were not displayed.
- Created `data/mock_registry.json`, a fictional registry of six partnership firms with PAN, GSTIN, Udyam and Shop Act records.
- Created six synthetic MSME packet folders under `data/synthetic_packets/`, each with plain-JSON documents: PAN extract, GST certificate, Udyam certificate, Shop Act / Partnership Deed and utility bill.
- Validated that all 30 JSON files parse and that none contains a 12-digit number run that could resemble an Aadhaar number.
- Committed the starter files as `d68e067` on `feat/agent-1-intake-pii-guard`.

**Packets:**

| Folder | Purpose |
|---|---|
| `packet_01_clean` | All documents valid, active and matching |
| `packet_02_minor_typo` | Address abbreviation difference ("Rd" vs "Road") |
| `packet_03_expired_license` | Shop Act licence expired 2026-08-15 (four months before the test date) |
| `packet_04_bad_gstin_checksum` | GSTIN check digit wrong; embedded PAN does not match the PAN card |
| `packet_05_name_conflict_missing_doc` | Trade name conflicts between deed and utility bill; GST certificate missing |
| `packet_06_pii_and_unreadable` | Synthetic PII placeholders (`[Aadhaar Redacted]`, `[SENSITIVE_ID_TEST_PATTERN]`, test phone and email) and one page marked unreadable |

**Files created or modified:**
- `README.md`: this section added. Earlier content is unchanged.
- `data/mock_registry.json` and 29 JSON documents across the six packet folders.

**Key decisions:**
- All identifiers are fabricated. PANs, GSTINs, Udyam numbers and account numbers follow the public formats but are not real. The GSTIN check digits are computed, so the packet 04 failure is deliberate.
- Test data is kept in JSON so that Agent 1 can parse it without OCR.

**Open issue:** The domain-model question from the previous step (checker versus hand-run MSME review) is still open. This step does not resolve it.

### Step 2: Agent 1 Grilling, Glossary & Architecture Decision Records

**Date:** 15 Dec 2026
**Commit with glossary, ADRs and spec:** `0200aa2` on `feat/agent-1-intake-pii-guard`

**Context:** Agent 1 (Intake & PII Guard) is the first KYCBOT component. Its job is to redact personal identifiers locally, extract fields with citations, and hand a sanitized packet to Agent 2, the deterministic rule verifier. The questions raised in Step 1 were replaced by this design round, because the Agent 1 design was the next blocker.

**What Claude Code did:**
- Loaded the `grilling` and `domain-modeling` skills.
- Read `CLAUDE.md`, `decision.md`, `data/mock_registry.json` and all six synthetic packet folders.
- Asked 20 design questions in three rounds, each with a recommended answer. The user accepted every recommendation, with two refinements noted below.
- Wrote `GLOSSARY.md`, four ADRs and a design spec, and committed them.
- Wrote no application code. No tests or lint were run, because the new files are Markdown.

**The 20 grilling decisions:**

*Scope and vocabulary*
1. Glossary terms: Packet, Source file, Document, Page, Business PAN, Personal identifier, Redaction, Pre-masked placeholder, Redaction log, Field, Authorized signatory, Citation, Grounded, UNREADABLE_NEEDS_RESCAN, REDACTION_FAILED, Sanitized packet, NEEDS_ATTENTION and Agent 1 / Agent 2.
2. A Source file can hold several Documents. A combined Shop Act and Partnership Deed file is split, and each Document is classified separately.
3. v1 reads `.txt`, `.json` and text-layer PDFs only. No OCR. An image-only PDF page is UNREADABLE_NEEDS_RESCAN.
4. The LLM sits behind a client interface. A deterministic fake client keeps tests and CI offline.
5. Grounding: an extracted value must appear in the redacted text at its Citation. Only case and whitespace differences are tolerated. Otherwise the value is dropped and the Page is marked UNREADABLE_NEEDS_RESCAN.
6. Mask Aadhaar numbers, non-business PANs, all phone numbers and all emails. Keep the business PAN, GSTIN, Udyam number, business address and all names.
7. Signatory names are sent to the LLM unmasked. Recorded in ADR-0001.
8. The business PAN is the one on the PAN Document and the Udyam certificate. It is not identified by the PAN's fourth letter.
9. Pre-masked placeholders pass through and are counted separately as `pre_masked`.
10. The redaction log holds counts and `{file, page, line or json_pointer}` only. No digits, last-4 values or hashes.
11. Agent 1 is extractive only. It does no cross-document checks, GSTIN checksums, registry lookups, expiry judgements or missing-document verdicts. Recorded in ADR-0003.
12. Citations use `{source_file, page, line}` for text and PDF, and `{source_file, page, json_pointer}` for JSON. Redaction never changes line count.
13. Dependencies: `pydantic` and `pypdf`, and nothing else for Agent 1.

*Quality and failure handling*
14. UNREADABLE_NEEDS_RESCAN triggers: empty or unreadable source text, no text layer, more than 30% non-printable characters, legibility below 0.80, or a grounding failure. The 0.80 and 30% values are named constants for tuning on real packets.
15. Every Field is always present with one status: `FOUND`, `NOT_PRESENT`, `UNGROUNDED` or `ON_UNREADABLE_PAGE`.
16. The sanitized packet has no page text and no timestamp, so identical input gives byte-identical output.
17. Values are stored as printed (trimmed). Dates become ISO `YYYY-MM-DD` only when unambiguous. Ambiguous dates are `UNGROUNDED`.
18. Fail closed: a re-scan runs before each LLM call. A hit or a crash marks that Document REDACTION_FAILED, the packet becomes NEEDS_ATTENTION, and other Documents still run. Recorded in ADR-0004.
19. Prompt injection: text goes to the model as delimited data, with no tools and structured output only. Instruction-like phrases flag the Page SUSPECTED_INJECTION without being stripped. Values are capped at 300 characters.
20. CLI: `python -m finai.agent1 <packet_dir> --out <dir>`. Exit codes: 0 clean, 1 NEEDS_ATTENTION, 2 bad usage, 3 internal error.

**Refinements from the user:** Decision 5 tolerates whitespace and case differences only. Decision 10 cites JSON by `json_pointer`. Decision 14 records the thresholds as named constants in a config module.

**Architecture Decision Records in `docs/adr/`:**
- `0001-signatory-names-reach-external-llm.md`: names go to the external LLM unmasked, and the DPDP Act risk is recorded.
- `0002-drop-ungrounded-extractions.md`: values not found in their citation are dropped.
- `0003-agent-1-is-extractive-only.md`: Agent 2 is the only judge.
- `0004-fail-closed-per-document-redaction.md`: a redaction failure withholds only that Document.

**Other files:**
- `GLOSSARY.md`: the Agent 1 vocabulary above, with `_Avoid_` lists.
- `.scratch/agent-1-intake-pii-guard/spec.md`: the full settled design, so the build does not depend on this conversation.
- `README.md`: this section added. Earlier content is unchanged.

**Open issues:**
- The Step 1 product question is still open. `decision.md` describes a hand-run review of redacted MSME packets, and this section describes Agent 1 for KYCBOT. The product section above still describes the 1A KYB checker. These need reconciling before the build goes further.
- The named constant module has not been created, because no code has been written yet.

### Step 3: Agent 1 Prototype Verdict, Specification & Build Tickets

**Date:** 15 Dec 2026
**Commits:** `9d260a5` (spec, glossary and tickets), `8e22272` (prototype verdict), prototype `afde5a6` on the throwaway branch `throwaway/agent1-inspector-prototype`

**Context:** Before writing code, Claude Code built a throwaway UI prototype to decide how a Branch Officer inspects Agent 1's output. It then rewrote the Agent 1 spec and cut the build into three sequential tickets.

**Prototype verdict: Variant A (document cards)**
- Three throwaway layouts in one standalone HTML file: A document cards, B field ledger, C citation trail. Each shows Documents, redaction counts, Field statuses with citations, warnings and the `sanitized_packet.json` preview.
- Variant A was chosen: a Document list on the left, and on the right the Fields, statuses, redaction summary and citations.
- Officers verify a value by opening the cited source file, because the packet stores no page text (Q16 holds).
- Checked: the script parses, and the pane rendered Variant A. Variants B and C and the switcher were not checked in a browser.
- The prototype lives on `throwaway/agent1-inspector-prototype` and is not merged into main.

**Specification decisions** (`.scratch/agent-1-intake-pii-guard/spec.md`)
- **CLI:** `python -m finai.agent1 <packet_dir> --out <dir>`. Exit codes: 0 `COMPLETE`, 1 `NEEDS_ATTENTION`, 2 bad usage, 3 internal error.
- **Input:** text-only v1: `.txt`, `.json` and text-layer `.pdf`. A file that yields several Documents is split, one Document per segment.
- **Redaction:** local, fail-closed, counts-only log. A file that fails the re-scan is withheld whole, as an `UNKNOWN` Document with status `REDACTION_FAILED` (this refines ADR-0004).
- **Business PAN rule (refines Q8):** a PAN is kept if it appears in two or more Source files, or is inside a GSTIN. Any other PAN is masked. One known limit is recorded in the spec.
- **LLM:** a deterministic fake client for offline tests. The real vendor client is a separate ticket.
- **Grounding:** values must match the cited text, ignoring only case and whitespace (ADR-0002).
- **Dates:** ISO and month-name forms are normalised. Ambiguous numeric dates stay as printed, marked `UNGROUNDED`.
- **Injection:** flagged as `SUSPECTED_INJECTION` on the Page, never stripped.
- **Schema:** Pydantic, with no page text and no timestamp. Packet status is derived from the contents. A valid sample passes, and a wrong status or a stray list value is rejected. This was checked in a throwaway environment, not added to the project.
- **Scope beyond Q20:** `NEEDS_ATTENTION` also covers `UNGROUNDED` and `ON_UNREADABLE_PAGE` Fields.
- **Out of scope:** OCR, Agent 2 checks (ADR-0003), Agent 3 case-brief reasoning.

**Build tickets** (`.scratch/agent-1-intake-pii-guard/issues/`)
- `01-pii-guard-rescan-injection.md`: no blockers. Redaction, re-scan, injection detection and constants, with pytest checks for zero raw leaks.
- `02-reader-splitter-client-grounding.md`: blocked by 01. Reader, splitter, fake client and grounding. Heaviest ticket; the date rules move to 03 if it overruns.
- `03-schema-cli-e2e.md`: blocked by 01 and 02. Pydantic schema, CLI with exit codes, and the end-to-end suite across all six packets.

**Open items**
- Step 2's decision 8 still gives the old Business PAN wording. This section records the refinement, and Step 2 is left unchanged.
- The Step 1 product question is still open: `decision.md` (hand-run MSME review) versus the 1A checker described above.
- The officer UI must open the cited source file. The design for reaching the original files is not yet written.
- No application code has been written yet.

### Step 4A: Ticket 01, Local PII Guard & Prompt-Injection Detector

Local, offline, fail-closed redaction of Aadhaar numbers, phones, emails and non-business PANs (the Business PAN is kept), with a re-scan that withholds any file that still looks leaky, and a prompt-injection phrase scan. Logs hold counts and locations only. Verified: `.env` is git-ignored (`git check-ignore -v .env`), Ticket 01 tests pass.

### Step 4B: Ticket 02, Document Splitter, Field Extractor & Grounding Checker

`ingest.py` reads `.txt`, `.json` and `.pdf` text layers into Pages and flags UNREADABLE_NEEDS_RESCAN pages. `llm.py` defines the pluggable `LLMClient` and a deterministic `FakeLLMClient`. `extract.py` splits files into Documents and grounds every value verbatim (case and whitespace only) at its citation (`{source_file, page, line}` or `{source_file, page, json_pointer}`); ungrounded values are dropped (ADR-0002). Dates normalise to `YYYY-MM-DD`; numeric non-ISO dates stay as printed.

### Step 4C: Ticket 03, Sanitized Packet Schema, CLI & End-to-End Tests

`schema.py` is the Pydantic handoff (no page text, no timestamp, derived status). `python -m finai.agent1 <packet_dir> --out <dir>` writes `sanitized_packet.json`, prints one line, and exits 0 (COMPLETE), 1 (NEEDS_ATTENTION), 2 (bad usage) or 3 (internal/schema error, nothing written). End-to-end tests cover all six synthetic packets and byte-identical reruns.

### Step 4D: Agent 1 Retrospective & Merge to Main

Top 3 takeaways:
1. **Redaction before classification costs us the Business PAN rule.** A PAN that appears in only one file and no GSTIN is masked, so its Field is NOT_PRESENT. Improvement: also keep a PAN that sits next to a "PAN" label on a PAN document.
2. **Line-based redaction can break JSON.** An unquoted 12-digit number becomes invalid JSON after masking, so grounding fails closed for that whole file. Improvement: redact string leaves, not text lines.
3. **Grounding is a substring check, so short values can ground by accident.** Improvement: require a whole-token match and cite the exact leaf, not a container.

Final result: `pytest -v` gives 62 passed; ruff check and format are clean. Packet 06 exits 1 (NEEDS_ATTENTION) with phone 1, email 1, pre_masked 2 and utility bill page 2 unreadable. Agent 1 merged to `main`.

## KYCBOT backend (applications, agents, manager console)

- Roles: `owner`, `officer` (levels `junior_reviewer`, `credit_officer`, `auditor`), `manager`. Officer sign-up needs a single-use code from the manager console.
- Pipeline per application: Reader (AI #1, literal copy, local Privacy Shield) -> Smart Checker (plain Python) -> Investigator (AI #2) -> Case Partner (AI #3, RAG per `business_key`) -> Reply Assistant (AI #4). Agents 2-4 reach data only through the live FastMCP gateway (`mcp_client.py`); Gate 1/Gate 2 and `mcp_traces` live in `mcp_server.py`.
- Data: SQLite + local vault when `SUPABASE_URL` is unset (tests, first run). With Supabase set, apply `supabase/migrations/0001_kycbot_schema.sql` (tables, pgvector, private `pannadesk-documents` bucket) and set `SUPABASE_DB_URL`.
- Demo: `FINAI_SEED_DEMO=1 FINAI_SEED_PASSWORD=...` creates `manager@`, `officer@`, `owner@kycbot.test` and 7 synthetic files (`data/synthetic_packets`, `data/synthetic_apps/packet_07_messy_invoice`).
