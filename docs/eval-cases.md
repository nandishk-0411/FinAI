# Eval cases: full portal QA pass

Run on 17 Dec 2026 against `feat/ocr-agents-2-3-api` @ `74030e9`. Backend: `uvicorn finai.api.app:default_app --factory` with `FINAI_DEMO_MODE=1` and the six fixtures seeded (eval date 2026-12-15). Web: `npm run dev` in `web/`, driven with headless Chrome at 1366px and 390px.

Logins: `CLIENT-DEMO-01` and `OFFICER-DEMO-01` no longer exist; ADR-0013 replaced them with real accounts. I tested with a client account and an officer account made with the dev invite code `OFFICER-INVITE-DEV`. The client uploaded all six fixture folders through `POST /api/client/packets`, because seeded packets belong to `SEED-FIXTURE` and clients cannot see them.

## Packets

Expected status comes from the README packet table and ADR-0006: every synthetic PAN carries one `PAN_ENTITY_TYPE` soft flag, so a clean packet is `SOFT_FLAG`, not `PASS`.

| Packet ID | Expected status | Actual status (officer) | Client status | Pass/fail |
|---|---|---|---|---|
| packet_01_clean | SOFT_FLAG (F-008 only) | SOFT_FLAG (F-008) | UNDER_REVIEW, no actions | Pass |
| packet_02_minor_typo | SOFT_FLAG (address) | SOFT_FLAG (F-008, F-027 address) | ACTION_NEEDED: align address | Pass |
| packet_03_expired_license | HARD_FAIL (licence expired) | HARD_FAIL (F-014, F-019) | ACTION_NEEDED: renew licence | Pass |
| packet_04_bad_gstin_checksum | HARD_FAIL (check digit, PAN in GSTIN) | HARD_FAIL (F-011, F-012) | ACTION_NEEDED: new GST certificate | Pass |
| packet_05_name_conflict_missing_doc | MISSING_OR_UNVERIFIED (no GST cert; trade name) | MISSING_OR_UNVERIFIED (F-002, F-021) | ACTION_NEEDED: upload GST, align name | Pass |
| packet_06_pii_and_unreadable | MISSING_OR_UNVERIFIED, intake NEEDS_ATTENTION | MISSING_OR_UNVERIFIED, NEEDS_ATTENTION; phone 1, email 1, pre-masked 2 | ACTION_NEEDED: rescan utility bill p2 | Pass |

The client payloads for all six carried no rule ids, finding ids, status codes, officer notes, PANs, phones, emails or Aadhaar-shaped numbers. The officer clicked through all four Workbench panels and one citation drawer per packet, with no errors in the console. Layout glitches are filed as #48.

## Edge cases

| Case | Expected | Actual | Pass/fail |
|---|---|---|---|
| Approve a HARD_FAIL packet (03, 04) via API | 409 | 409 | Pass |
| Approve button on HARD_FAIL in UI | disabled | disabled | Pass |
| Decision `"approve"` (lowercase) | rejected | 422 | Pass |
| Reason of 2 or 9 characters via API | 422 | 200, stored | Fail (#35, fix in PR #43) |
| Reason `"   ok   "` via API | 422 | 200, stored as `ok` | Fail (#35) |
| Reason of 9 characters in UI | submit disabled | disabled | Pass |
| Reason of whitespace only / 1001 chars | 422 | 422 | Pass |
| Client calls officer decision route | 403 | 403 | Pass |
| Client opens a seeded packet id | 404 | 404 | Pass |
| Upload `.docx` / `.exe` | 400 | 400 (UI also refuses) | Pass |
| Upload `demo_ack=false` | 400 | 400 | Pass |
| Upload a zero-byte `.txt`, `.json` or `.pdf` | 400 | 200, packet created, UI says "checks are finished" | Fail (#46) |
| Upload invalid JSON / non-PDF bytes named `.pdf` | 400 or 422 | 200, packet created | Fail (#46) |
| Upload a lone fake `.png` without OCR installed | 422 | 422 with OCR hint | Pass |
| Citation on `.json` (pointer) and `.txt` (line) | 200 excerpt | 200 | Pass |
| Citation on text-layer `.pdf` | 200, redacted excerpt | 200, PAN masked | Pass |
| Citation on `.jpg` | 422, no text layer | 422 "No text layer available" | Pass |
| Citation path traversal `../packet_02/...` | 422 | 422 | Pass |
| Citation page 0 / 99 | 422 | 422 | Pass |
| Approve packet 05 (required document missing) | blocked, or the client does not see outstanding actions | 200; client sees APPROVED alongside "Please upload your GST registration certificate" | Fail (#44) |
| Approve packet 06 (intake NEEDS_ATTENTION) | needs a policy decision | 200, APPROVED | Question (#44) |
| Request rescan on packet 01 (no checklist items) | client is told what to rescan | ACTION_NEEDED with no actions and "with the branch team" message | Fail (#45) |
| 390px viewport, client and officer | no page-level horizontal scroll | page is 492px (client) and 850px (officer) wide | Fail (#39, fix in PR #43) |

## PII gate probes

Filed as #47.

The probes ran `finai.gates.pii_guard` (the output gate) and `finai.agent1.redact.detect` (the intake redactor) on single strings. Both gave the same result for every probe.

| Probe | Caught |
|---|---|
| Aadhaar (spaced, dashed, run together) | Yes |
| Phone (+91, dashed, landline) | Yes |
| Email | Yes |
| Personal PAN, upper case | Yes |
| 12-digit bank account number | Yes (as Aadhaar; over-masking is safe) |
| PAN in lower case / with spaces | No |
| Email written as "name at domain dot com" | No |
| Passport number, voter id (EPIC), date of birth | No |
| Person name ("Proprietor: Ravi Kumar Sharma") | No: names pass by design (ADR-0001) |
| Street address (flat, road, PIN) | No: business addresses pass by design, so a proprietor's home address in free text also passes |

## Blueprint PNGs

I opened all six files in `Documents/design/exports/` (`00-full-blueprint.png` to `05-screen-5.png`). None shows browser tabs, an address bar, an email, a username or a local folder path, and none has embedded text metadata. Two optional fixes: the mockups use real-sounding business names ("Shree Balaji Industries", "Bharat Traders", "Kavita Ent.") where the synthetic fixture names would be safer, and the MCP tool names shown (`days_to_pay`, `forecast_turnover`) no longer match `mcp_server.py`.

## Second-pass additions (independent re-run, 17 Dec 2026)

A second tester re-ran the same flows with the API and Playwright. Results agree with the tables above: all six packets match, client payloads carry no rule ids, officer notes or PII, and the six PNGs are clean. New findings only:

| Case | Expected | Actual | Pass/fail |
|---|---|---|---|
| Real-looking PAN + Aadhaar inside a text-layer **PDF** upload | 422 like `.txt`/`.json` | 200; raw PDF stored and downloadable by the client | Fail (#51) |
| `ESCALATE_HARD_FAIL` on a SOFT_FLAG packet; ESCALATE then APPROVE by one officer | blocked / needs a second person | 200 / 200 | Fail (comment on #44) |
| Whitespace-only `.txt` upload | 4xx | 200, empty file stored | Fail (comment on #46) |
| Citation on `.png` / scanned PDF | clear "no preview" state | 422 "No text layer available" (OCR output not exercised, docling not installed) | Pass |
| Citation on an unclassified upload showing its own synthetic PAN | shown | `[WITHHELD]` (no allowed business PAN for non-classified files) | Fail (#55) |
| Aadhaar as `2345.6789.0123` / `2345/6789/0123` / two spaces, spelled-out phone, `name @ domain.com`, 15-digit account, driving licence, address and DOB in a citation excerpt | masked | not masked | Fail (comment on #47) |
| Client portal at 390 px | no sideways scroll | `scrollWidth` 492 | Fail (#54) |
| Officer queue at 768 px | no sideways scroll | main column 857 px, `scrollWidth` 871 | Fail (comment on #39) |
| Client "My packets" after 24 uploads | rows distinguishable | identical `PKT-<hex>` rows, no names or filter | Fail (#54) |

Not covered: real OCR (docling absent), TimesFM weights, OTP/2FA flows.
