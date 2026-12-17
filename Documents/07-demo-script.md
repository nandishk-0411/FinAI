# 07 Demo Script (about 8 minutes)

All data is synthetic. Say "No Mismatch Found for the named checks", never "clean" or "verified". Slides: [08-slides.md](08-slides.md).

## Setup (once, before the audience arrives)
```bash
pip install -e ".[api]" && uvicorn finai.api.app:default_app --factory --port 8000
```
```bash
cd web && npm install && npm run dev
```
Open http://localhost:5173. The six fixture packets load at startup. A restart wipes decisions (in-memory store), so restart between rehearsals.

## Flow
| Min | Do | Say | Expect |
|---|---|---|---|
| 0:00 | Slides 1-3 | A branch officer checks 5 to 8 documents per MSME application by hand. RBI para 17(10) and 17(12) require PAN and GST to be verified at the issuing authority. KYCBOT does the cross-checking and shows its evidence; the officer decides. | |
| 1:30 | Log in as `OFFICER-DEMO-01` (demo chip) | Demo ids only, no real sign-in yet. That is on our security list. | Officer Overview: KPIs and a queue of six packets |
| 2:00 | Open **01 Clean packet** | The name is a trap: it still shows a SOFT_FLAG, so we never call a packet "clean". | `PAN_ENTITY_TYPE` SOFT_FLAG: the PAN's 4th letter does not match a partnership firm (ADR-0006). Document Inspector shows redaction counts, never raw Aadhaar or PAN |
| 3:00 | Click a citation | Every flag points at a file and line. The excerpt is redacted before it leaves the server. | Citation drawer with a redacted excerpt |
| 3:30 | Open **04 Bad GSTIN checksum** | Pure Python rules, no LLM judges anything. | HARD_FAIL on `GSTIN_CHECKSUM` and `GSTIN_PAN_MATCH` (RBI 17(12)); SOFT_FLAG on `REGISTRY_GSTIN` |
| 4:30 | Open **03 Expired licence**, then Case Brief | Agent 3 writes the brief from Agent 2's findings only. Each sentence cites a finding id, or the brief is rejected. | HARD_FAIL `LICENCE_EXPIRY` and `REGISTRY_STATUS` (RBI 31(2)); brief sentences carry finding ids |
| 5:30 | Ledger sales-range chart | Declared monthly sales against a forecast band. Outside the band is a question for the officer, not a fraud verdict. | Badge reads "baseline_fallback": TimesFM 2.5 weights are not installed in this demo. Say so |
| 6:00 | Try to approve **03** | HARD_FAIL cannot be approved. The decision needs a reason of at least 10 characters (RBI 18 for rejections). | Approve is blocked; Request Rescan or Escalate Hard Fail with a reason is allowed |
| 6:45 | Open **05**, then **06** | Missing GST certificate; an unreadable page and PII. | **05**: `REQUIRED_DOC` MISSING_OR_UNVERIFIED (RBI 34). **06**: packet status NEEDS_ATTENTION, shown as not clean |
| 7:15 | MCP & Audit tab, slides 9-10 | AI tools can read and can request a decision. They cannot approve. The audit log is in memory today; the permanent log, real login and encrypted storage are the next sprint (`security-checklist.md`). | Tool cards; one audit entry per decision |
| 8:00 | Close on slide 12 | Ask: 20 redacted packets, hand-checked in 5 working days, Rs 20,000. | |

## If something fails
- Web shows an offline banner: the API is not running; start uvicorn (port 8000).
- Chart is empty: check `data/synthetic_forecasts/` exists in the checkout.
- Do not upload real documents. Uploads need the demo acknowledgement and text files that look real are refused.

## Questions to expect
- *Does AI decide?* No. Agent 1 extracts, Agent 2 (plain Python) judges, Agent 3 writes from findings, the officer decides (RBI 13).
- *Where does personal data go?* Aadhaar, personal PAN, phone and email are masked before any LLM call; signatory names are not (ADR-0001).
- *Which RBI text?* Commercial Banks KYC Directions 2025. NBFC and co-op versions differ and are not yet mapped.
- *Is it production-ready?* No. Login, encrypted storage, upload scanning and the permanent audit log are listed in `security-checklist.md`.
