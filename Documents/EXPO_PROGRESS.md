# Expo progress log
Version 0.3 | 23 December 2026

The table is the state on 23 December 2026; the entries below say how each result was obtained. It is not a release sign-off.
Record private incidents and credentials outside this public repo.

| Workstream | Status | Evidence / next action |
|---|---|---|
| Functional branch with the UI redesign | Joined | `integration/expo-redesign`, PR 72 included. `main` is unchanged. |
| Python, browser, lint, build | See the last entry | GitHub runs them on every push to the branch. |
| Privacy and roles | Tested by script | `tests/security/`, `tests/agentic/`; an independent check is still open. |
| Specialists, MCP, search | Tested | Real mode of each one is in the last entry. |
| Preview website, database, storage | Tested end to end | All three portals, 10 owners and 4 officers at once: `EXPO_TEST_REPORT.md`. |
| Cloud document reader | Running for the preview | On Azure since 23 December. One paper at a time, so a crowd uploading together waits. |
| Expo UX | Joined | Owner's review, real phones, Safari and Firefox are open. |
| Architecture infographic | Not started | |
| Production release | Not approved | Checklist in `EXPO_RELEASE_AND_INTEGRATION.md`. |

## Open owner decisions
- Expo date and expected number of visitors.
- Professor's latest feedback; required vs proposed new features.
- For the release: move the one document reader to production, or pay for a second (about $37.53 a month more).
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

### 23 December 2026: overnight functional work
Branch `integration/expo-redesign`, functional session. No screen was changed: the UI team owns the redesign. New API pieces
for them are in `docs/api-new-for-ui.md`. Nothing deployed, nothing merged into `main`.

- **Privacy.** Chat text for a model is default deny: unknown words are hidden, so a name needs no label, capital letter or
  known language to stay private. Filenames become `FILE_1`. Tests: `tests/security/test_names_on_one_line.py`.
- **Case Partner.** The worker now runs it for every case, once per state, in the background. Memory of earlier visits: a
  decided case is remembered for the same owner's business only, and shown apart from current evidence. The copilot can use it.
- **Officer corrections.** They now count for the checks, with limits: only for values read by OCR; a corrected sum must still
  be acknowledged with a justification; a PAN or GSTIN disagreement stays blocked. A crash in the decision step when a case
  had no older check result is fixed.
- **Reports** can be downloaded by the owner and the assigned officer (escaped, no scripts, audited).
- **Acceptance scenario** (35 x 250 = 8750 against 9750), start to finish: `tests/agentic/test_expo_scenario.py`.
- **Many users:** 8 owners, 24 files, two copies of the app and two workers on a real Postgres: nothing lost, doubled or
  mixed; the same decision sent to both copies at once was stored once; all still there from a fresh copy
  (`tests/test_many_users.py`). This is not a speed or capacity measurement.
- **Preview database** (`kycbot-expo-preview`), checked read-only: 38 tables, all with row security, no browser rights on any
  table, none of our functions open to browsers, one private bucket, no users, cases or files. Its columns are identical to
  a fresh install of our migrations. Sign-in, roles and storage **through the app** against it are not tested: that needs
  the owner's database password and service key.
- **Worker image** built and tested on GitHub's free runners (no secrets, nothing published): 2.2 GB, not root, base image
  pinned, ready without network, reads six made-up scans with phone and Aadhaar numbers masked, and refuses to start
  without its database settings. Peak memory 2.3 GB; with 2 GB it was killed. **The host needs 4 GB.**
- **Live Gemini** (`gemini-3.5-flash-lite`, free tier, made-up documents, after the privacy tests passed):
  two visits of one business, 39 calls, 33 answered, 5 busy (503), 1 rate limited (429), all recovered or retried. Brief, Case Partner,
  copilot and owner chat ran on the model. No name, business name or PAN from the documents or typed in chat was in any request.
  An empty copilot answer was found and fixed.
  Evaluation: 64 of 64 citations valid, 48 of 48 explanations grounded, 0 private values sent, 8 of 8 injection cases
  handled; in 2 of 8 cases the rules replaced the Case Partner's answer (3 of 8 the day before).
- **CI** now also runs on `integration/**` branches.

Known limits: chat questions with unusual words lose those words for the model; questions typed in Hindi or Gujarati
reach the model as hidden, so the answer comes from the case's own open items.

### 23 December 2026: independent review of the overnight changes
Fixed, each with a test:
- A reason typed by an officer ("Please ask <name> to sign") was part of the requirements sent to the model, unmasked.
  No run so far had such a reason with a name. All staff-typed text is now default deny, in every model path, including the two
  optional decision services that are not in use.
- `.json` filenames, names in square brackets, and numbers typed in pieces were not hidden.
- A correction could clear a softer finding (an expired licence, for example) without a trace. Every finding removed by a
  correction must now be acknowledged, and is remembered for the next visit.
- A memory error could have shown an error after a decision was saved.

Accepted limit: a name made only of everyday words ("Will Price") is not recognised in chat.

### 23 December 2026: second half of the night, final results
Branch `integration/expo-redesign`, tested commit `8533ef7`. No screen was changed; nothing deployed or merged.

Found by new tests and fixed:
- **Several chats at the same moment could freeze the server for good.** One tool server was shared by all requests. The
  version on `main` has the same fault (`tests/test_gateway_overlap.py`, `tests/agentic/test_rough_conditions.py`).
- Hindi and Gujarati papers were never recognised, and their labels not read, so their sums were not checked
  (`tests/ai/test_indian_languages.py`). A PAN paper that mentions a partnership was taken for a deed.
- A PDF with invisible text was believed over what it shows (`tests/ai/test_hidden_text.py`).
- Settings from two different Supabase projects now stop the start. New `/api/ready` for uptime checks (`tests/test_readiness.py`).

Also new: one made-up person followed through every output in three languages (`tests/security/test_privacy_matrix.py`), and
a real worker process killed half way (`tests/ai/test_worker_restart.py`).

Results on `8533ef7`:
- Python with the real OCR tests: **942 passed**, 0 failed, 2 skipped (need Ollama), 1 expected failure (Gujarati, one route).
- Browser tests 21 of 21; ruff and the production build pass; npm reports no known vulnerabilities.
- GitHub: CI on the same commit passes; the worker image was last built and tested on `1b02d48`, which has the same application code.
- Live Gemini, last run: 35 calls, 34 answered, 1 rate limited; nothing private in any request.

Documents: `EXPO_EVIDENCE.md` (facts for the presentation), `EXPO_RELEASE_AND_INTEGRATION.md` (joining the redesign, release,
rollback), `EXPO_ACCEPTANCE_EVIDENCE.md`, `EXPO_WORKER_AND_PREVIEW.md`, `docs/api-new-for-ui.md`.

Waiting for the owner: the preview's three secrets and database, a worker host, Google sign-in for the preview, the merge.

### 23 December 2026: UI redesign on `ui/expo-final-design`
- Built on `integration/expo-redesign` (`d88c7bf`) plus the landing work of PR 71. Front end only; not merged, not deployed.
- Landing page now follows one made-up invoice from upload to decision. All three portals, sign-in, profile and security are
  redesigned on one design system, using the existing endpoints. Report: `docs/ui-redesign.md`.
- Browser tests 22 of 22 in sample mode; production build passes; no sideways scroll from 320 to 1440 px.
- Fixed: opening a case that fails to load no longer leaves the previous business on screen.
- Not checked: live AI mode, Safari, Firefox, real phones, a screen reader. Needs the owner's review before integration.
- The three new API pieces (Case Partner result, value corrections, report download) now have screens. No screen starts a
  specialist run; see "Needs the backend session" in the report.

### 23 December 2026: preview checks and audit of the automatic workflow
Branch `integration/expo-redesign`, code commit `62f422a`. Nothing merged into `main`, no production change, nothing bought.

**Did the redesign break anything?** No. No backend call used by a screen was removed, seven were added, and the supervisor,
assignment and manager API files were not changed by it. The faults below were older.

Found by new tests and fixed:
- A finished case waited for an officer until every file of every case in the queue had been read.
- A case stopped by the privacy check never got an officer, so nobody could see it.
- Suspending an officer left their open cases with them; reactivating one did not pick up waiting cases.
- One broken case could stop assignment for all others. "Run supervisor now" always reported 0 assignments.
  (`tests/agentic/test_workflow_audit.py`)
- **With Hindi and Gujarati switched on, as in the worker image, every value of a clean English scan came back as "cannot
  read".** Tesseract returns single words and they were stored as separate lines. Found by the first browser run on that
  image (`tests/ai/test_docling_real.py`).
- One live explanation used the word "fraudulent" and an internal check number. Such wording is now replaced or removed.
- A sign-up address opened from a sign-in page still showed sign-in.

| Component | Implemented and connected | Runs in tests | Ran live on Gemini (this laptop, made-up papers) | Ran on the preview |
|---|---|---|---|---|
| Reader | yes | yes, real Docling and OCR | not a model | no, no worker |
| Smart Checker | yes | yes | fixed rules, no model | no, no worker |
| Investigator, fair explanations | yes | yes | yes | no, no worker |
| Case Partner, memory of earlier visits | yes | yes | yes | no, no worker |
| Reply Assistant | yes | yes | yes | not tried |
| Officer Copilot | yes | yes | yes | no, needs a read case |
| Supervisor, automatic assignment | yes | yes | yes, one case | run is queued; no worker |
| Gate 1 and Gate 2 | yes | yes, blocked calls included | fixed rules, no model | not tried |

The preview has the pipeline, supervisor and demo mode on, outside AI off. Its one case waits only for a running worker.
Not automatic, by design or missing: no screen or upload gives a case a branch, so the branch rule exists but never applies;
cases of an officer who is only "away" stay with them until the manager moves them; `finai.eval` results are not stored on
the preview, so the page says "Not run".

Preview speed: `/api/ready` answered 25 of 25 simultaneous requests, median 0.5 s, first request after a pause 2.5 s. This
is one light request, not a load test.

Results on `62f422a`, on GitHub:
- Python 960 passed, 0 failed, 9 skipped (tools missing there; the OCR ones run on the laptop: 13 passed, 1 expected
  failure, Gujarati by one route). Browser 22 of 22. Production build, ruff and the worker image pass.
- **The whole workflow in a browser on scanned papers, read by the worker image within 4 GB: 7 of 7** (`worker-image.yml`).
  Upload, reading, assignment, masked copy, copilot, request for one file, its replacement, decision, manager override.
  The agents ran in sample mode: no model was asked. The same has not yet been shown on the deployed preview.
- Final code commit `fc7f070` (raw language codes no longer shown to officers): the same checks pass again, 960 Python,
  22 browser, and 7 of 7 on scans in the worker image.

## 23 December 2026: the document reader on Azure
- Owner approved $37.53 a month from the student credit. Before creating it: subscription `AzureForStudents`, spending limit on,
  6 processors allowed and 2 used, price exactly $37.53; data in, the first 100 GB out each month and Cloud Shell cost nothing.
- One machine in Indonesia Central, 4 GB. No inbound rule was added, password login is off. No key is on it yet.
- On the machine, without network: sample PDF and scan read in 23 seconds; six made-up papers in two cases read, masked and
  checked inside the 3.3 GB limit (peak 3.1 GB, which includes file cache), about a minute in all.
- A stand-in reader that hung was restarted at the next 5-minute check, and one that was killed within seconds
  (`worker/azure/test_recovery.sh`).
- Switched off in 35 seconds (Azure says "deallocated") and on again in 74 seconds.
- Fixed on the way: the machine would not have made the masked scan copies officers see (`FINAI_PREPARE_MASKED`); a reader that
  hangs is now restarted, not only one that crashes; a new account's missing processors are explained.
- Not done: nothing has been read on the preview yet, so the preview workflow, several cases and officers there, and the
  redesigned owner portal there are all still open.

## 23 December 2026: the whole workflow on the preview, with the Azure reader
- The owner entered the two preview keys. Upload, reading, checks, assignment, copilot, replacement, decision, repeat application
  and manager figures ran on the preview with several people at once. Results, faults and fixes: `EXPO_TEST_REPORT.md`.
- External AI stayed off, so the agents ran in sample mode or by fixed rules. No AI model was asked.
- Open: the site sometimes answers late just after it is opened, cause not found (`EXPO_TEST_REPORT.md`, section 7).
- Not done: rejection as a decision; real phones, Safari, Firefox and a screen reader; a rehearsed rollback; anything on production.

## 24 December 2026: production reader, first night
- The Azure reader works for production since 23 December, 18:06 UTC. `APP-cf4b0936` and `APP-1e441a66`: four files read, checked and
  passed to their officer. `APP-de79d165` and `APP-faa6a2db` are blocked: nothing read, no agent action.
- Watched from 18:25 to 00:10 UTC, every 15 minutes: 24 of 24 checks fine (site, database, reader). No runtime errors on Vercel.
  The audit history from before the release is unchanged (655 records, same fingerprint). Live version unchanged.
- Pull request 74 (`702573b`), not merged and not deployed: laptop animations, honest document status, no false "hard to read" message,
  safeguards before Gemini. GitHub: Python, web and browser checks pass. The whole workflow with the real reader passed 7 of 7 on the
  laptop, before the last Gemini safeguards were added.
- Not shown on production: automatic assignment, resubmission, a person's decision. Gemini has never been asked by the live site.
  Rolling back the site and moving the reader back to the preview were not rehearsed.

## 24 December 2026: PR 74 released
- Merged 02:46 UTC as `61238c2` after a teammate's approval and the owner's release approval; live since 02:48 as
  `dpl_QScjFvbjp8MpgvnpZcbmdH43LhCY`. Go back to: `dpl_4BLnrrgCJYV8fBBhuGZfHN93cu3d`. The Azure reader runs the same version. Gemini is off.
- Landing page on the live site: moves in Chrome and Edge at 1280x585, 1093x486, 1366x640, 1920x950 and phone size (47 to 60 pictures a
  second, two sizes 45 to 48); still, as intended, below 450 pixels of height.
- Live workflow test, case `APP-a49166a1` (made-up papers): upload, reading, the flagged invoice and **automatic assignment** worked on
  production in under a minute. Still to do: the officer's review and request, the replacement, the decision.
- Both blocked cases: nothing read, no agent action, before and after the release.
- Masking of cards, on the laptop with the real reader: PAN, Aadhaar front and Aadhaar back in the real layout, made-up people, a full 12-digit number
  with a wrong check digit, each as a scan and a phone photo. Nothing private was readable in the six officer copies (by eye and by reading them again),
  the officer page or the report. **Known limit, before any real document:** the private database keeps the name, birth date, address and once
  the first digits of the virtual ID from an Aadhaar card (never its full number); officers do not see them.
- **The whole workflow has now been shown on production** with `APP-a49166a1` (made-up papers, no AI model): upload, reading, masking, automatic
  assignment, the officer's request for one file, its replacement, the officer's decision (03:39 UTC) and what the owner sees. No errors on Vercel.
  Not yet done there: rejection, and decisions on the two older test cases.

## 24 December 2026: Gemini on, live site
- Approved by the owner for made-up documents. Live since 03:57 UTC as `dpl_8HDpe6ps2xFW8ZBRfjN11uZA4y5Z` (same code, `61238c2`). Without Gemini:
  `dpl_QScjFvbjp8MpgvnpZcbmdH43LhCY`. Model `gemini-3.5-flash-lite`; the reader reports `live`; the manager chose Live.
- Case `APP-596ef692`, from each agent's own record: Investigator, explanations, Case Partner, Supervisor (5 of 5 steps), officer choice and the wording of
  owner messages ran on Gemini. Reply Assistant: Google answered the call (200) and the reply was right in about 3 seconds.
- No errors; nothing read or done on the two blocked cases.
- Seen: the manager's chat switch is easy to misread. It pauses the chat when clicked at "AI chat is on", and the owner then only reads
  "The service had a problem".
- 05:11 UTC: copilot ran on Gemini (`mode=model`, no flags), right answer, sources on the quantity, rate and total lines. 05:15: officer's request sent.
  05:16: corrected invoice uploaded; only that file was read again, clean in 22 seconds; Supervisor finished 3 of 3 steps on Gemini. The explanations had
  nothing to explain, so no model was called, and it says so.
- Case report: its text is written by fixed rules. The model refresh has no button in the screens and has not been run on the live site.
- Wrong wording by the model: the Supervisor wrote "all required documents" were processed while PAN, GST certificate and bank statement are missing. The
  route it chose (to an officer) was right and the missing papers are still listed to the owner. Its notes are not a completeness check.
- The officer's choices are Approve, Request more documents and Escalate; there is no "Reject". Escalated on the live site at 05:19 UTC: recorded, shown to the
  manager as an exception, and the owner reads that it went to a manager.
- `APP-faa6a2db` has three waiting reads with 0 attempts; nothing has been read on either blocked case.
- Pull request 75 (Supervisor's notes follow the checklist): approved by `faiths-maker`, all checks passed, merged as `9411fd9`. Website live 05:37 UTC as
  `dpl_6yHX9uGQYRU3gwAzHdXiMRp22HWR`, reader updated 05:38, healthy. Proven on `APP-fbacb544`. Full summary: `EXPO_FINAL_REPORT.md`.
- 06:50 UTC: at the owner's request, the 7 cases of one owner account were deleted from the live site with their 20 files, for a clean start at the Expo.
  The test cases named above (`APP-a49166a1`, `APP-596ef692`, `APP-fbacb544`, `APP-cf4b0936`) no longer exist; their history entries do. Cases of other
  accounts are unchanged; the two blocked cases stay blocked and unread. 30 made-up documents in 6 cases were made on the owner's laptop and read
  correctly by the real reader there.
