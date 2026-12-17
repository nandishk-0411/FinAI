# 01 Products: Market & Product Category

## Target market
Indian banks and NBFCs that onboard small-business (MSME) customers and lenders that pre-check credit applications. First pilots: urban co-operative banks and NBFCs (see root README).

## Product category
B2B RegTech: **MSME Onboarding & Credit Pre-Check Copilot**. It assists the officer; it never approves anything itself.

## Primary user
**Branch Onboarding Officer.** Receives a packet of documents, must check them against registries and RBI KYC Directions, and sign off. Secondary: Ops Head (reviews queue), Lender (reads the final brief).

## Core MSME document types
| Type | What we read from it |
|---|---|
| `PAN` | Business PAN, legal name |
| `GST` | GSTIN, trade name, constitution, address |
| `Udyam` | Udyam number, enterprise name, PAN |
| `Shop Act` | Licence number, validity, address |
| `Partnership Deed` | Firm name, partners/signatories, date |
| `Utility Bill` | Address, name, bill date |

## Session 6 use case: monthly turnover / GST anomaly detection
Compare the applicant's declared monthly turnover and GST-reported sales against a forecast range from TimesFM 2.5. A month outside the forecast range (for example a +47% quarter-end spike) becomes a `SOFT_FLAG` with the forecast band and source figures cited. It is a prompt for the officer to ask questions, never a fraud verdict.

## Out of scope (v1)
Video KYC (OCR now exists: Docling, ADR-0005), AML/sanctions, core-banking integration, CKYCR upload, autonomous approval.

## Checklist
- [ ] Confirm product definition: hand-run MSME review (`decision.md`) vs KYB checker (root README); record in an ADR
- [ ] Validate user flow with 2 branch officers (interview notes in `research_notes/`)
- [ ] Write pilot success metrics (time per packet, mismatches caught)
- [ ] Define the per-institution rule differences (NBFC, co-op bank)
- [ ] List data needed for the turnover/GST anomaly check and its synthetic test series
- [ ] Define wording rules ("No Mismatch Found for named Checks", never "verified")
