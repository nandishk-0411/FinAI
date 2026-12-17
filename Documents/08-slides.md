---
marp: true
theme: default
paginate: true
title: KYCBOT
---
<!-- Render: npx @marp-team/marp-cli Documents/08-slides.md --pptx (or --pdf). Speaker notes are the HTML comments. -->

# KYCBOT
### MSME onboarding pre-check for bank and NBFC officers
Synthetic-data demo

---

# The problem
- An officer checks 5 to 8 messy documents per MSME application
- RBI requires PAN and GST to be verified at the issuing authority (Directions para 17(10), 17(12))
- Today: by hand, and one missed mismatch is a penalty risk

<!-- Penalty example from README: IDFC First Bank, Rs 38.60 lakh, proprietorship current accounts. -->

---

# What KYCBOT does
Reads the packet, cross-checks it, shows its evidence.
**The officer decides.**

Not a verdict engine. Not approval. Not a replacement for the bank's KYC policy.

---

# How it works
Upload → **Agent 1** extracts and masks PII → **Agent 2** applies rules → **Agent 3** writes a cited brief → **Officer** signs off

- Agent 2 is plain Python: GSTIN checksum, PAN/GSTIN match, expiry, missing documents, registry lookups
- Agent 3 may only cite Agent 2's findings

---

# Every flag shows its evidence
- File, page, line, and the RBI paragraph it relates to
- Four verdicts only: PASS · SOFT_FLAG · HARD_FAIL · UNREADABLE_NEEDS_RESCAN
- We never say "clean" or "verified": "No Mismatch Found for the named checks"

---

# Live demo
Six synthetic packets: soft flag · expired licence · bad GSTIN · missing document · unreadable page

<!-- Follow 07-demo-script.md -->

---

# Rules mapped to RBI paragraphs
| Check | Para |
|---|---|
| Partnership documents | 34 |
| Company / sole-proprietor documents | 33 / 30-32 |
| PAN, GSTIN verification | 17(10), 17(12) |
| Beneficial owners (>10%, >15%) | 5(1)(iv), 38 |
| Human decision, rejection reason | 13, 18 |
| Record retention (5 years) | 50 |

Commercial Banks KYC Directions, 2025. Other lender types are separate texts.

---

# Sales-range check
Declared monthly sales against a forecast band. Outside the band is a **SOFT_FLAG**: a question for the officer, never a fraud verdict.

Demo uses a labelled baseline; TimesFM 2.5 (Apache 2.0) is wired in but its weights have not been run yet.

---

# Guardrails in code, not prompts
- Zero raw PII in browser payloads (outbound gate)
- Redaction fails closed per document
- Agent 3 output rejected if any sentence lacks a finding id
- AI tools (MCP) are read-only; they can request a decision, not make one
- HARD_FAIL cannot be approved

---

# Honest status
**Built:** 3 agents, API, officer and client portals, MCP server
**Before a real pilot** (`security-checklist.md`):
- Real login, roles, maker-checker
- Encrypted storage and retention rules (RBI para 50, DPDP Act)
- Safer uploads: malware scan, content-type checks
- Permanent, tamper-evident audit log

---

# Who pays, and why
- Rs 35 per application, 3,000 applications a month: bank pays about Rs 1.05 lakh, saves about Rs 2.7 lakh of officer time
- All figures are our assumptions until timed on real packets

---

# The ask
**20 redacted MSME packets, hand-checked in 5 working days, cited mismatch list: Rs 20,000.**
No install, no IT, no live data. Advisory only; the officer decides.

Then: a second batch, then Rs 35 per application.
