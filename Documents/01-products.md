# 01 Products: Market & Product Category

## Target market
Indian banks and NBFCs that serve small businesses (MSMEs), and the shop owners who apply to them. First pilots: urban co-operative banks and NBFCs (see root README).

## Product category
B2B RegTech: **PannaDesk, a fair paper-review desk for small-business onboarding and loan pre-checks.** It assists the officer; it never approves anything itself.

## Users
| Role | What they do |
|---|---|
| **Business Owner** | Starts a Full Business Onboarding or a Light-Paperwork Loan Review, uploads papers, sees a plain checklist, chats with the Reply Assistant, can ask a bank officer |
| **Bank Officer** (Junior Reviewer, Credit Officer, Auditor) | Works the inbox, reviews what the Reader saw, checks numbers and rules, reads the story, signs off a decision |
| **Branch Manager** | Issues expiring officer login codes, manages staff, assigns files, sets AI mode, pauses AI chat, reads the oversight log |

## Two journeys
1. **Full Business Onboarding**: new relationship; registration, licence, address, agreement papers.
2. **Light-Paperwork Loan Review**: existing customer; a recent bill, statement or licence.

## The desk (who does what)
Smart Checker (plain Python, no AI) and four AI helpers: Reader, Investigator, Case Partner, Reply Assistant. See [03-architecture.md](03-architecture.md) and ADR-0014.

## Core document types
| Type | What we read from it |
|---|---|
| `PAN` | Business PAN, legal name |
| `GST` | GSTIN, trade name, constitution, address |
| `Udyam` | Udyam number, enterprise name, PAN |
| `Shop Act` | Licence number, validity, address |
| `Partnership Deed` | Firm name, partners/signatories, date |
| `Utility Bill` | Address, name, bill date |

## Session 6 use case: monthly sales trend
Compare reported monthly sales against an expected range. A month outside it becomes a `SOFT_FLAG` (shown as `Worth a Look`) with the range and figures cited. It is a prompt for a question, never a fraud verdict. The baseline range is used until TimesFM weights are installed.

## Out of scope (v1)
Video KYC, AML/sanctions, core-banking integration, CKYCR upload, autonomous approval.

## Checklist
- [ ] Validate both journeys with 2 branch officers and 2 shop owners
- [ ] Write pilot success metrics (time per file, mismatches caught)
- [ ] Define per-institution rule differences (NBFC, co-op bank)
- [ ] Define wording rules ("No Mismatch Found for named checks", never "verified")
- [x] Rebrand to PannaDesk and plain-English copy (ADR-0014)
