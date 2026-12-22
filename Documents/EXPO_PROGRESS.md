# Expo progress log
Version 0.2 | 22 December 2026

This is a planning snapshot, not an independent verification of the local fix worktree or a release sign-off. Record private incidents and credentials outside this public repo.

| Workstream | Status | Evidence / next action |
|---|---|---|
| Existing UI development baseline | Public team baseline available | Read docs/ui-dev-setup.md; do not confuse sample mode with live AI. |
| Functional correction branch | Baseline recorded | `fix/privacy-release` at `5af4506`; see the entry below. |
| Python regression suite | Passing in parts on the final code | Both failures fixed at the cause. One uninterrupted full run on the release candidate is still due. |
| Lint/format | Passed | On the final code. |
| Browser regression / build | Passed | 21 of 21; production build succeeds. |
| Privacy and RBAC acceptance | Pending independent acceptance | Use controlled synthetic test harness and private findings. |
| Agent/MCP/RAG verification | Pending acceptance | Record actual execution mode, citations and traces by capability. |
| Cloud worker + preview | Pending verification | Prove HTTPS, database/storage persistence, queue and live worker; no promotion yet. |
| Expo UX | Teammates own design and implementation; in progress (owner reported) | Their own Claude sessions integrate UI/UX effects on isolated UI branches; review PRs and coordinate integration after baseline verification. |
| Architecture infographic/docs | Planned | Whole workflow with correction loop, no invented metrics. |
| Production release | Not approved | Owner reviews evidence and preview first. |

## Open owner decisions
- Expo date and expected number of visitors.
- Professor's latest feedback; required vs proposed new features.
- Final design direction, team PRs and integration order.
- Approved worker/model infrastructure and spending limit.
- Final release approval.

## Handover
This documentation branch is separate from active functional and UI branches. Integrate only the four planning documents after reviewing existing instructions, maintaining local privacy and operational restrictions. Do not merge the entire baseline branch as a side effect.

## Entry template
- Date / milestone:
- Branch / commit / owner:
- Change summary:
- Tests run (commands, results, skipped reasons):
- Sanitized evidence references:
- Remaining risks and blockers:
- Next action and required approvals:

## Entries

### 22 December 2026: functional baseline (phase A)
- Branch / commit / owner: `fix/privacy-release` at `5af4506`, functional session. Local only; not pushed.
- Change summary: default-deny masked copies and model text; names hidden in officer fields; per-file
  replacement requests; owner decision notice; business type; repeat clicks recorded once; pages and
  uploads no longer wait for a model; missing papers must be acknowledged before approval; system ids
  and evidence versions can no longer be altered by masking.
- Tests run, all on synthetic data with external AI off:
  - `pytest` on `6ab9b69`, OCR included: 799 passed, 1 failed, 2 skipped, 1 xfailed. The failure was a
    behaviour change of ours, since reverted.
  - On the final code (`5af4506`): agentic, security, API and workflow suites, 275 passed. An earlier run
    of these, during which the laptop slept, had one failure in `test_model_egress.py`; it has passed
    in every run since and its cause is not proven.
  - Playwright: 21 of 21. `ruff check`, `ruff format --check` and the production build pass.
  - Skipped: two tests that need a local Ollama model. Expected failure: Gujarati through Docling with
    Tesseract, measured as poor in `docs/ocr-benchmark.md`.
- Live model run: one full journey on `gemini-3.5-flash-lite` with generated documents, on `8c170a0`:
  passed. 25 calls, 18 answered, 7 answered "busy" (503). No test name, business name or PAN was in any
  request.
- Not done: Case Partner not exercised with a live model; nothing tested on Supabase or a hosted worker;
  CI has not run on this branch; evaluation suite not run.
- Remaining blockers: worker host, preview database and migrations, integration of the redesign merged
  to `main` in PR 70 (three conflicting files).
- Next action and required approvals: owner reviews the status report, then approves the preview
  database, the worker host and the integration order.

### 22 December 2026: preview database and first push
- Branch / owner: `fix/privacy-release`, functional session. Pushed for independent review; not merged.
- Scan before the push: no secret patterns in the unpublished commits or in everything the branch adds
  to `main`; the local model key is not in the unpublished commits. Identifiers are test values, mail
  domains are reserved or test ones. The added screenshots were already public on other branches; they
  were looked at after the push and show made-up businesses and demo accounts only.
- Vercel: automatic builds are off for `fix/**` and `integration/**` (`vercel.json`). GitHub shows no
  Vercel status for the pushed commit.
- Preview database: separate free Supabase project `kycbot-expo-preview` (Mumbai), empty. Schema: four
  base migrations, the five new ones, and one that removes every table grant from the browser roles.
  Checked: 38 tables, all with row security and no policies, no browser grants, pgvector 0.8.2, one
  private bucket with a 10 MB limit. No production data or keys were copied. The production project
  still has only its original four migrations.
- Not done: application sign-in and roles against this database, the worker, and any deployment.
- Next: portal fixes, live Case Partner and RAG tests, evaluation, integration of PR 70, full run,
  worker host comparison.

### 22 December 2026: portal fixes
- Branch / owner: `fix/privacy-release`, functional session.
- Fixed, each with a regression test (`tests/agentic/test_reported_issues.py`, `tests/test_clean_preview.py`):
  plain wording instead of `CASE_1`, `pan_card` and "shape format check"; officer shown as "Officer Demo"
  instead of "Officer D. Officer"; a replacement file says what it replaces while it is read; required
  papers are labelled "Required" and nothing is asked for on a completed case; the owner chatbot keeps a
  correct AI answer and only adds what it left out; no duplicate-partner finding from two masked names;
  manager exceptions no longer count replaced files or decided cases; the API and worker no longer crash
  each other when both create the demo accounts at the same moment.
- Checked and sound: the owner's final report holds no internal detail; manager figures match the stored
  records (now a test). Officers can open masked copies of replaced versions.
- Tests: Python without the OCR-marked tests 813 passed, 2 skipped (need Ollama), 1 xfailed (Gujarati); the
  seeding fix and its test came after that run and were run on their own. Playwright 21 of 21. Ruff and the
  production build pass.
- Limits kept on purpose: an officer's field correction does not unlock approval, the owner must replace the
  file; `ai/doctools.py` is tested but nothing calls it.

### 22 December 2026: live model tests and evaluation
- Model `gemini-3.5-flash-lite` (free tier), generated documents, isolated database. Mode of each specialist:

  | Specialist | Mode seen | Where it runs |
  |---|---|---|
  | Reader | local Docling and OCR, no model | background worker, every upload |
  | Investigator | live Gemini | background worker, every case |
  | Case Partner | live Gemini | only when an officer calls `/analyze` through the API; no screen does |
  | Reply Assistant and Officer Copilot | live Gemini | owner chat and officer copilot |

- The Case Partner had never been confirmed live. It now has: questions only about listed case items, owner
  checklist from the rules. **No portal screen starts it or shows its questions**; the officer's brief comes
  from the Investigator and the rules. Connecting it is an owner decision.
- Retrieval: an officer gets only the case's own business; another officer's case is 404; owner and manager
  are refused. The copilot cites the exact quantity, rate and total lines and finds nothing of another case.
- One case: 20 calls, 18 answered, 2 "busy" (503). No generated name, business name or PAN in any request.
- Fail-closed, with the real connection: a PAN, a phone number or a labelled name placed in the evidence
  gave 0 requests and a case marked for manual review.
- Evaluation `python -m finai.eval`: gates pass, but its model is scripted, so it does not measure Gemini.
  The same eight reasoning cases with real Gemini: 64 of 64 citations valid, 48 of 48 explanations grounded,
  0 of 20 forbidden values sent, 8 of 8 injection cases handled. In 3 of 8 cases the Case Partner answer had
  the wrong number of questions and the rules answered instead. Issue detection (16 of 16) is the rules' work.
- Found and fixed, with tests (`tests/security/test_names_on_one_line.py`): the older reader left a second
  name on the same line, all-capitals names and lists of names readable. An officer could fetch such a name
  through the API, and a flagged clause could have sent it to the model; no request in these runs did.
  Also: visit memory said "All checks passed" for a scan whose total was wrong; the chatbot repeated an
  invoice request it had already made.
- Tests after these changes: the whole Python suite without OCR-marked tests, 826 passed, 2 skipped, 1 xfailed.
- Memory: the worker peaked at 1.72 GB while reading one scan and one short PDF.


### 22 December 2026: redesign combined on `integration/expo-redesign`
- Branch from `fix/privacy-release` with `origin/main` (`2416791`) merged in. Not merged anywhere, not deployed.
- The home and sign-in pages are the teammates' redesign. The three portals keep their blue design and working
  screens (`Officer.tsx`: ours; the redesign had only recoloured parts that no longer exist).
- The role is called **KYC Officer** everywhere, as in the portals; the redesign said "Officer".
- Home page wording corrected where the app does not do it: no check against official records, no loan
  journey (that section now describes the three portals), and the Reply Assistant can answer an owner directly.
- The redesign's stylesheet leaked into the portals: rotated logo, dark checkbox and select controls, two phone
  screens scrolling sideways (officer Evidence, manager Officers). Fixed in `ds.css`; the phone test now opens every tab.
- Checked by screenshot at 1280 px and 390 px: home, sign-in and every tab of the three portals; no sideways
  scroll. The text contrast check found one shortfall, a decorative "/" in the page path.

### 23 December 2026: code review of the combined branch
Two independent reviews (coding rules, and the plan). Fixed, each with a test where it is code:
- Masking still missed names after "/", ", and", numbered lists, a share such as "(50%)", "Partner Name:",
  capital "AND", surnames that are also labels ("Pan"), and names typed in small letters after "Owner:" in chat.
- The owner chatbot could pass on "your GST certificate is not required" when it was. The rules now answer.
- A "both partners have the same name" claim about hidden names is also removed from the AI summary.
- Home page: examples the portals do not have (sales trends, call guide) are marked as illustrations, the
  Reader is called OCR and not AI, and personal details are no longer said to be hidden "before anything is saved".
- "Bank Officer" on the sign-up page is now "KYC Officer". Some sentences still say "a bank officer decides".
- `PRODUCT.md` and ADR-0009 now describe the redesign.

Known limits: names typed without a label ("my partner asha patel"), and labels in Hindi or Gujarati, are not
recognised in chat. Document text is safer: it shows only known words. The case facts, chat and report routes have separate
output filters; joining them is a later clean-up.

New: `Documents/EXPO_WORKER_AND_PREVIEW.md`, the worker host comparison and the Vercel preview checklist
(prepared only; nothing was set up).

### 23 December 2026: full test run on the combined code (`7aa1693`)
- Python with the real OCR tests: 847 passed, 0 failed, 2 skipped, 1 expected failure. Skipped: both need Ollama,
  which is not installed. Expected failure: Gujarati through Docling with Tesseract.
- Browser tests 21 of 21; ruff check and format clean; production build passes.
- `test_model_egress.py`, which failed once in an earlier run, passed here. The earlier cause is still unproven.
- Not re-run after the review fixes: the live Gemini tests. The masking changes only hide more text.
- Still open: worker host, Vercel preview settings and deployment, and whether an officer screen should start the Case Partner.

### 23 December 2026: UI redesign on `ui/expo-final-design`
- Built on `integration/expo-redesign` (`c837513`) plus the landing work of PR 71. Front end only; not merged, not deployed.
- Landing page now follows one made-up invoice from upload to decision. All three portals, sign-in, profile and security are
  redesigned on one design system, using the existing endpoints. Report: `docs/ui-redesign.md`.
- Browser tests 22 of 22 in sample mode; production build passes; no sideways scroll from 320 to 1440 px.
- Fixed: opening a case that fails to load no longer leaves the previous business on screen.
- Not checked: live AI mode, Safari, Firefox, real phones, a screen reader. Needs the owner's review before integration.
- The three new API pieces (Case Partner result, value corrections, report download) now have screens. No screen starts a
  specialist run; see "Needs the backend session" in the report.
