# UI redesign: design and implementation report

Front end only (`web/`). No API, agent, masking, auth, database, Supabase or Vercel file changed.
All records in the screenshots are made up.

## Design

- **One system, two rooms.** `web/src/ds.css` holds every colour, space and type token. Business owners get ivory
  paper; officers and managers get an espresso desk, where a masked document is the brightest thing on screen.
- **Orange means "act here".** Status colours always come with an icon and a word.
- **Motion explains.** It shows an invoice changing state, a file moving through its steps, or a chart settling.
  It never delays a button. With reduced motion on, or on very short screens, the landing page becomes a plain page.

## What changed

| Area | Before | Now |
|---|---|---|
| Landing | Story led by sales forecasting | One made-up invoice (35 x 250, total written 9,750) followed from upload to decision; a Smart Checker visitors can try; a labelled blocked-action demo; real portal screenshots |
| Business Owner | Status first, next step below | "What to do now" first, with the upload button in it; per-file progress; file preview; the 8 real stages; Reply Assistant |
| KYC Officer | Five tabs with mixed contents | A workbench: Case brief, Documents (Reader), Evidence, Smart Checker, Investigator, Case Partner, Communication, Decision, Safety and activity, with the Copilot beside them |
| Manager | Number tiles and chips | Bars and split bars from stored records; plain empty states where nothing is stored |
| Sign-in, profile, security | Shared generic page | Role-specific copy, clear forms; the same auth calls, 2FA and Google sign-in |

New API pieces from `docs/api-new-for-ui.md` that now have a screen:

- **Case Partner:** the result the worker prepares, with earlier visits kept apart from current findings.
- **Corrections:** an officer picks a value beside the masked page and corrects a misreading. The original reading stays, the
  server decides whether the checks may use it, and an approval still needs the tick and the justification.
- **Reports:** "Download file" in the owner and officer report windows.

Also fixed: moving from one case to another could leave the first business on screen when the second could not be
opened. Each case now starts from an empty screen (`Officer.tsx`, `Owner.tsx`), with a browser test.

## Real and illustrative

- Portals show only what the API returns. There is no sample data in the front end.
- The landing workflow, the Reader and Investigator scenes and the blocked action are illustrations, and say so.
- The landing Smart Checker runs in the browser. Its arithmetic and GSTIN rules match `src/finai/agent2/identifiers.py`.
- Not claimed anywhere: guaranteed privacy, official registry checks, AI accuracy figures.

## Checks

- Type check and production build pass. Browser tests: 22 of 22, with new checks for the Smart Checker, the blocked
  action, each workbench section, the locked decision, corrections, the report download and the stale-case fix. No assertion was weakened; the landing
  assertions follow the new headline and stage names.
- Landing at 320, 390, 768, 1024 and 1440 px, and with reduced motion: no page errors, no sideways scroll.
- Every portal screen at 320, 390, 768, 1024 and 1440 px: no sideways scroll or page errors.
- Text contrast (4.5:1, large text 3:1) measured on the portal screens at 1440 px, solid backgrounds only.
- By hand on a real scan read with local OCR: correcting a total, approving with the tick and reason, and the same business
  returning with its earlier visit shown.
- Not checked: Safari, Firefox, real phones, a screen reader, live AI mode, Google sign-in against a real account.

`scan.png` in the browser tests needs an OCR engine (`pip install -e .[ocr]`). Without one, the owner upload test fails on
any branch.

## Needs the backend session

1. **Copilot sample answers** hide ordinary words ("No partner [HIDDEN] document"), which makes them hard to read.
2. **Wording from the API:** "1 discrepancies"; "bank officer" where the product says KYC Officer; the officer's file note
   says "your other documents", which is written for the owner.
3. **Trends:** no history is stored, so the manager console shows current totals only.
4. **Owner messages:** automatic updates and Reply Assistant answers have the same sender, so the page labels both "KYCBOT".
5. **Fair explanations** (one worrying reading beside the everyday ones) come only from `POST /api/applications/{id}/analyze`,
   which the worker does not run. No screen starts it, so new cases show "has not run". Could the worker prepare it too?
6. **Corrections** find a value by `evidence_id` alone, and two values on one line can share it. The screen offers a correction
   only for the first one; accepting the field name as well would lift that. `corrections[]` also lacks the document id.
7. The Decision form opens with Approve selected, as before. Starting with nothing selected would be safer.

## Screenshots

`docs/screenshots/redesign/` holds before and after for each portal, sign-in and the landing page (desktop, and phone after).
`docs/screenshots/*.png` are regenerated with `E2E_SHOTS=1`.
