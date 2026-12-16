# FinAI

AI-assisted compliance tooling for Indian financial institutions. Our first product is a **branch KYB onboarding checker**: a workbench that helps bank and NBFC officers verify small-business customers against official registries, with every flag traceable to its source record and the RBI KYC Directions paragraph it fails.

> Status: research complete, MVP not yet started.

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

## Development

```bash
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
ruff check . && ruff format --check . && pytest
```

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

## Session 6: Website Creation Documents & Wireframes

The KYCBOT website blueprint (products, design, architecture, engineering, planning, decisions) is indexed in [Documents/README.md](Documents/README.md). Editable Excalidraw wireframe of the five portal screens: [Documents/design/wireframes/kycbot-portal.excalidraw](Documents/design/wireframes/kycbot-portal.excalidraw).

### Run the KYCBOT portal (Session 6)

```bash
cd web
npm install
npm run dev     # http://localhost:5173
npm run build   # type-check and production build
```

Design files and the blueprint documents are in [Documents/](Documents/README.md); the editable wireframe is [Documents/design/wireframes/kycbot-portal.excalidraw](Documents/design/wireframes/kycbot-portal.excalidraw). The portal uses synthetic data only.
