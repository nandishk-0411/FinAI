# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Stack
Existing app in `web/` (branch `feat/ocr-agents-2-3-api`): React + Vite + Tailwind, recharts, lucide-react, served by a FastAPI backend in `src/finai/api/`. Desktop-first.

## Users
Primary: Branch Onboarding Officer at an Indian bank or NBFC. Receives a packet of MSME documents, checks it against official registries and the RBI KYC Directions, and signs off. Secondary: Ops Head (reviews the queue) and Lender (reads the final brief).

## Product Purpose
KYCBOT (FinAI's first product) is an MSME onboarding and credit pre-check copilot. It reads the documents, reconciles them against registry data, and shows the officer every mismatch with its source. Success: less time per packet and more real mismatches caught, measured in a pilot.

## Positioning
It assists the officer and never approves anything itself. Every flag cites its source record, a timestamp and the RBI paragraph it relates to. Wording rule: "No Mismatch Found for named Checks", never "verified" or "clean".

## Operating Context
Branch desks working through document packets: PAN, GST, Udyam, Shop Act, Partnership Deed, Utility Bill. Registry data comes from licensed pay-per-use APIs. Maker-checker approvals, an immutable audit log, and PDF/JSON export. Pilots target urban co-operative banks and NBFCs.

## Capabilities and Constraints
Out of scope for v1: video KYC, AML/sanctions screening, core-banking integration, CKYCR upload, autonomous approval. Open decision: the README frames the product as a KYB checker and `decision.md` as a hand-run MSME review; recorded here as the KYCBOT copilot, with an ADR still to confirm. Per-institution rules for NBFCs and co-op banks are not yet defined.

## Brand Commitments
Product name KYCBOT (company: FinAI). The home and sign-in pages in `web/` are the incumbent visual world (the three portals share it: ivory paper for owners, espresso desk for officers and managers, `web/src/ds.css`): espresso-black canvas, amber glow, Plus Jakarta Sans headings over Inter body text, semantic colour reserved for the four verdicts (tokens in `web/src/index.css`). `Documents/design/` (navy/emerald wireframes) is earlier planning and is superseded where it disagrees with `web/`.

## Evidence on Hand
Research report and notes in `reports/`, `research/` and `research_notes/`. No pilot data, officer interviews, or customer testimonials yet; do not fabricate any.

## Product Principles
1. The officer decides; the tool informs.
2. Every claim is traceable to a source record and a regulation paragraph.
3. Say what was checked and what was not; never imply completeness.
4. A flag is a prompt for a question, not a verdict.

## Accessibility & Inclusion
Not yet established; default to WCAG AA for long-session desk use.
