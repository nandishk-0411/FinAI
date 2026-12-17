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

## Monthly turnover / GST anomaly check
Compare the applicant's declared monthly turnover and GST-reported sales against a forecast range from TimesFM 2.5. A month outside the forecast range (for example a +47% quarter-end spike) becomes a `SOFT_FLAG` with the forecast band and source figures cited. It is a prompt for the officer to ask questions, never a fraud verdict.

## Out of scope (v1)
Video KYC, AML/sanctions screening, core-banking integration, CKYCR upload, autonomous approval. (Document OCR is in scope: Docling, ADR-0005.)

## Product decision
Decided 15 Dec 2026 (`decision.md`): the product is the Branch Officer Pre-Check Copilot. We first sell a hand-run review of 20 redacted packets, then build on real packets once a lender pays. The tool never approves anything.

## RBI KYC Directions: paragraph map
Source: *Reserve Bank of India (Commercial Banks – Know Your Customer) Directions, 2025*, [RBI page](https://www.rbi.org.in/scripts/BS_ViewMasDirections.aspx?id=13141) (read in full on 17 Dec 2026). This is the commercial-bank text; NBFC, co-operative bank and small finance bank versions are separate documents and their paragraph numbers differ (the rural co-operative text numbers sole proprietors 29-31). Check the "updated as on" date of the version a client uses.

| Agent 2 rule (`rule_id`) | RBI paragraph |
|---|---|
| `REQUIRED_DOC`, `REQUIRED_FIELD` (partnership) | 34: registration certificate, partnership deed, firm PAN, partner names, registered and principal office address |
| `REQUIRED_DOC` (company, when added) | 33: certificate of incorporation, MoA/AoA, company PAN, board resolution and power of attorney, senior management, registered office |
| `REQUIRED_DOC` (sole proprietor, when added) | 30 (proprietor's CDD), 31 (any two business-activity proofs), 32 (one is enough at the bank's discretion, with contact point verification) |
| `PAN_FORMAT`, `PAN_ENTITY_TYPE`, `PAN_CROSS_DOC` | 17(10): verify PAN at the issuing authority's facility; 34(3) / 33(3): PAN of the firm or company |
| `GSTIN_FORMAT`, `GSTIN_CHECKSUM`, `GSTIN_PAN_MATCH`, `REGISTRY_GSTIN` | 17(12): verify GST number at the issuing authority's facility |
| `UDYAM_FORMAT`, `REGISTRY_UDYAM` | 31(1): Udyam Registration Certificate as proof of business |
| `LICENCE_EXPIRY`, `REGISTRY_STATUS` (Shop Act licence) | 31(2): licence under the Shop and Establishment Act |
| Utility bill address | 31(8): utility bills as proof of business; 32 proviso: confirm the business is at the stated address |
| `REGISTRY_LEGAL_NAME`, `REGISTRY_TRADE_NAME`, `UNVERIFIED_TIMEOUT` | 17(2): open no account if the documents are unreliable or CDD cannot be completed |
| Beneficial-owner check (not built) | 5(1)(iv): company and partnership more than 10%, unincorporated body more than 15%, trust beneficiary 10% or more; 38: identify and verify BOs |
| Officer decision and reason | 13: the bank may not outsource the KYC compliance decision; 18: record the reason for a rejection |
| Record keeping | 50: five years (see `security-checklist.md`) |
| CKYCR upload (out of scope) | 65(2): within 10 days of commencing the relationship |

The root README previously cited "paras 31-35"; the correct range for the per-constitution document lists is 30-37.

## Checklist
- [x] Product definition decided in `decision.md` (15 Dec 2026); [ ] still to record as an ADR
- [ ] Validate user flow with 2 branch officers (interview notes in `research_notes/`)
- [ ] Write pilot success metrics (time per packet, mismatches caught)
- [ ] Define the per-institution rule differences (NBFC, co-op bank): each has its own KYC Directions with different paragraph numbers
- [ ] Add rule ids for sole proprietors and companies; Agent 2 covers the partnership packet type only
- [ ] List data needed for the turnover/GST anomaly check and its synthetic test series
- [ ] Define wording rules ("No Mismatch Found for named Checks", never "verified")
