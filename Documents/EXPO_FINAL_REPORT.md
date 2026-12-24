# KYCBOT: final report before the Expo

24 December 2026. Website https://finai-peach.vercel.app, code `9411fd9` (pull requests 73, 74 and 75), on the website and the Azure reader, Gemini `gemini-3.5-flash-lite`. Made-up documents only.

## Did Gemini really run?

From the live records of case `APP-596ef692`, not from what the screens say.

| Agent | Ran on Gemini | Proof |
|---|---|---|
| Investigator | yes, twice | saved result `completed_live`, provider `gemini` |
| Fair explanations | yes, once | history entry `by: gemini`. The second time nothing was left to explain; no model was called, and the record says so |
| Case Partner | yes, twice | history entry `by: gemini`. Its officer questions come from Gemini; the owner's list of missing papers comes from rules |
| Supervisor | yes, 8 of 8 steps | every step marked `model`, no fallback |
| Officer choice | yes, once | assignment marked `model`, with its reason; the manager's screen shows "AI model" |
| Automatic owner messages | yes, 5 of 6 | marked `model`. The sixth, the officer's own request, is written by rules |
| Reply Assistant | yes, once | the server log shows Google's answer (200) at 04:03:43 UTC. The chat table keeps no marker, and Vercel keeps logs about an hour |
| Copilot | yes, once | saved answer `mode=model`, provider `gemini`; two calls to Google in the log |
| Case report text | **no** | written by fixed rules. The Gemini version has no button in the screens and was not run |

Reading files, masking, the exact checks and the first officer message are rules or text recognition, not Gemini. Decisions are made by people.

Earlier cases ran in Sample mode and are labelled so: 26 Supervisor steps marked `sample`, 8 marked `model`.

## Workflow proven on the live site

| Step | APP-a49166a1 (no model) | APP-596ef692 (Gemini) |
|---|---|---|
| Upload, reading, masking | yes | yes |
| Officer assigned automatically | yes | yes |
| Officer asks for one new file | yes | yes |
| Only that file is replaced and read again | yes | yes, 22 seconds |
| Decision by a person | approved, 03:39 UTC | escalated, 05:19 UTC |
| Owner is told | yes | yes: "passed to a manager for further review" |
| Manager sees it | yes | yes, under Exceptions and Decision review |

## Supervisor statement that was wrong: fixed and live

It wrote "all required documents are successfully processed" with the PAN card, GST certificate and bank statement missing. Its choice of step was right.
It had only been told about the uploaded files. Pull request 75 gives it the checklist and replaces any sentence about the whole set of papers that the
checklist does not support. Live since 05:37 UTC, reader since 05:38.

Checked on the live site with a new made-up case, `APP-fbacb544` (one invoice, three papers missing):

- 5 of 6 steps ran on Gemini. On the fifth it made a claim about the papers; the officer now reads "Required documents not yet read: PAN card, GST
  certificate and bank statement. (Written by rules from the document checklist.)"
- Gemini did not answer twice. The file was tried again by itself 10 seconds later and succeeded; the last Supervisor step used the rule and is
  marked `deterministic`, not AI.
- The old notes on `APP-596ef692` stay as history.

## Safeguards

- `APP-de79d165` and `APP-faa6a2db`: nothing read, no agent step, no AI answer. Three reads of `APP-faa6a2db` wait with 0 attempts.
- Masking checked on made-up PAN and Aadhaar layouts: nothing private readable in the masked copies.
- No website errors or warnings in the logs of either test, before or after the release.

## Limits to know

1. No official source (PAN, GST, Aadhaar) is connected. Never say a document was verified by the government.
2. Do not upload real papers, and do not let visitors upload their own cards: the private database keeps name, birth date and address from an Aadhaar card.
3. Gemini's free tier: Google may use the text sent, and has daily limits. When it does not answer, the site tries again or uses
   rules, and says so. This happened twice in the last live test.
4. AI wording can be wrong. In the officer choice it called earlier assignments a reason in favour; the candidates were otherwise equal.
5. The officer can approve, ask for more, or escalate. There is no "Reject".
6. Going back to an earlier version is prepared but was never rehearsed.
7. Keep the manager's AI chat switch on: when it is off, the owner only reads "The service had a problem".
8. The preview site has no document reader of its own.

## Going back

- Website before pull request 75, with Gemini: `dpl_8HDpe6ps2xFW8ZBRfjN11uZA4y5Z`.
- Website without Gemini: `dpl_QScjFvbjp8MpgvnpZcbmdH43LhCY`. Before pull request 74: `dpl_4BLnrrgCJYV8fBBhuGZfHN93cu3d` (it does not block `APP-faa6a2db`).
- Reader: `git checkout 61238c2` and `update` (before pull request 75). Without Gemini: `gemini-off`.

## Still open

- `APP-fbacb544` is an open test case with the second credit officer. Leave it, or record a decision.
- `APP-cf4b0936` and `APP-1e441a66` are with an auditor who can only view. A manager must move them to a credit officer.
- The owner must say whether the photos in the two blocked cases are made up. Until then they stay blocked.
