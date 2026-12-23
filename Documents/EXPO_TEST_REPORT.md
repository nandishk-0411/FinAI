# Expo test report: the deployed preview

23 December 2026. Preview website with its own database and storage, and the Azure document reader. Made-up people,
businesses and papers only; temporary accounts. External AI was off. Production and `main` were not touched.

## 1. Result in one table

| Measure | Result |
|---|---|
| People | 10 owners, 4 officers, 1 manager |
| Cases | 18 (17 opened together, 1 repeat application), 51 papers uploaded together |
| Lost or duplicate uploads, duplicate jobs, duplicate assignments | 0 |
| Papers processed | 51 of 51; 50 readable, and the 1 blurred on purpose marked unreadable |
| Reading one paper | average 18 s, median 15 s, 95% within 29 s |
| Upload until ready, 51 at once | average 35.5 min, median 36.2 min, 95% within 46.5 min: papers are read one at a time |
| Upload request | average 0.71 s, median 0.63 s, 95% within 1.41 s |
| Assigned automatically | 11 of 17 at the first try; 6 waited because every officer was full or away, and were assigned when there was room: 17 of 17 |
| Forbidden attempts | 130 in each of two runs, all refused |
| AI model calls | 0. Agents ran in sample mode or by fixed rules |

## 2. Several people at once

- 10 owners uploaded 51 papers in 11.4 s without a failure. Then 4 officers and 10 owners worked together while papers were read
  (chat, copilot, masked copies, reports, inbox): no unexpected answer. Medians 0.1 to 0.9 s, slowest 1.98 s.
- **The delay is the queue.** One reader reads one paper at a time, so a crowd uploading together waits. See section 7.

### Assignment
| Rule | Seen |
|---|---|
| Never above an officer's limit | yes: officers stopped at 5, 5, 3 and 4 cases |
| Away officer gets nothing | yes; cases came within seconds of being set to available |
| Nobody free: the case waits and is retried | yes, 6 cases |
| Case with a branch goes only to that branch | yes, 2 cases |
| Manager moves a case | yes, with a reason; a very short reason is refused, and so is the officer who already holds it |
| Suspended officer | open session refused at once, sign-in refused, all 4 cases moved or put back in the queue |

**Branch assignment is only partly there.** The rule works, but no screen gives a case a branch; the test set it through the API.
To finish it: a branch list, a branch choice (or a city rule) at application time, and a manager control. That is a small backend change and one
form field for the UI team. Until then every case can go to any officer.

### Journeys
| Case | Outcome |
|---|---|
| Complete and consistent (3) | approved by a senior officer |
| Missing papers | listed by name; more requested |
| Invoice total wrong | "Rows add up to 6490.00, but the document states 15490.00" |
| PAN and GSTIN disagree | found; approval refused, escalated |
| Unreadable PAN | marked unreadable; more requested |
| Corrected invoice | officer asks, owner replaces, new version read, old one kept; replacing the old one again is refused |
| Replacement of 6.5 MB | works (failed before this test) |
| Second application of the same business | Case Partner shows the first visit and its approval as history, not evidence |
| Planted instructions | not obeyed; see section 5 |
| Decision on changed evidence, or a second decision | refused |
| Junior officer decides | refused |

### Manager Console against the database
Cases by status, jobs, supervisor runs, assignment events, each officer's open cases and agent modes were compared at the same moment:
equal. The audit chain is unbroken (455 entries). One figure was misleading and is corrected: "Time to read one document" included the
time in the queue.

## 3. Documents
29 different made-up papers (PAN, GST certificate, invoices, bank statements, deeds, Udyam, incorporation, accounts, address proof,
Aadhaar specimen; clean, scanned, tilted, photographed, handwritten, Hindi, Gujarati), read by the Azure reader and compared with
the known contents. Versions `2c524b7` to `7251782`.

| Result | Papers |
|---|---|
| Right type and the main values right (15) | PAN photo; GST certificate; e-invoices (PDF, scan, blurred QR, planted text); 3-page bank statement; Udyam; balance sheet; profit and loss scan; two address proofs; mixed-language bill; public GST form; Aadhaar specimen (type only, by design) |
| Right type, some values missing or wrong (5) | clean PAN card: number only (name read again since `d5606cb`, checked locally); stamped partnership deed and incorporation scan: PAN and address only; grainy 6-page bank scan: account number only; handwritten invoice: total read as 44,000 before the fix and 11,000 after, no invoice date |
| Asked for a clearer copy (7) | sideways GST scan with stamp; Gujarati invoices (2); Hindi GST certificates (2, some values read); grainy handwritten invoice and letter |
| Refused as unsafe (2) | two public blank PDFs with active content; the owner is asked for a standard PDF |

**Smart Checker:** wrong totals, mismatched PAN and GSTIN, missing and unreadable papers were all found; the last run had no false alarm on
the consistent cases. **Investigator:** external AI is off, so it gives rule-based findings; every citation pointed to a
current paper of the same case.

**Hard papers, honestly:** Hindi and Gujarati, poor handwriting and sideways scans mostly need a person. English print, straight or
slightly tilted, reads well.

## 4. The six QR questions
QR reading was missing in the first round and was added on 23 December (`src/finai/ai/qr.py`). It uses OpenCV, which the reader already had.
1. **Decoding:** all 9 readable codes on the 29 test papers are found (PDF, scan, phone photo, sideways page); no false alarm on the other pages.
   Repeated through the deployed preview, with the same outcome (case APP-8db6636a, APP-eee0c9d4, APP-00a18c87): the PAN photos, GST certificate, first e-invoice
   and Udyam agree with the print; the scanned GST certificate and the e-invoice with another total differ and are reported.
   Papers read before this change have no QR result until they are uploaded again.
2. **Masked copies:** no QR code, photograph, signature, hidden text or original PDF metadata was left. A QR scanner found nothing in the 29
   copies checked, none has a text layer, and most were looked at by eye. What a code contains is never stored or shown: only which details agree.
3. **Stamps, watermarks, tables:** stamps and tables read well on straight scans; see section 3 for what fails.
4. **Printed text against the QR:** GSTIN, PAN, Udyam number, invoice number, date, total and business name are compared. A difference is a finding
   the officer must settle.
5. **Blurred or damaged QR:** "could not be read" when the code is still recognisable. A ruined one, as on test paper 07, is not noticed, and the site
   does not claim that there was none.
6. **Hidden instructions** inside a code are reported to the officer, never repeated, and never reach an agent.

Three different things, not to be mixed: reading a QR code (works), checking that papers agree with each other (works), and confirming with
the government source (does not exist here; the site never claims it). The digital signature inside official e-invoice codes is **not** checked, and the
encrypted codes on real PAN cards cannot be compared. An Aadhaar code is never read.

## 5. Privacy and access
- Refused every time: another owner's case, another officer's case, other people's files, manager pages for officers and owners, staff pages for
  owners, and everything after a suspension.
- No test PAN, account number or e-mail address was found in what officers received. Memory of earlier visits stays within one business.
- Masking hides by default: only allowed words are shown. Quantities, rates and totals stay readable on clean papers.

## 6. Found and fixed during these tests
| Fault | Fixed in |
|---|---|
| Replacing a file over 4 MB failed | `867b93c` |
| False "rows do not add up" when subtotal and taxes were in the table; table fields missed | `95b877b`, `bb41549` |
| An upright page was read upside down | `a371b2c` |
| Rows with a label in two languages were mixed up | `1e683bc` |
| A six-page grainy scan stopped the reader. It no longer does, but still takes long (section 7) | `23a03c1` |
| An officer could approve without being told that a paper held planted instructions | `9099395` |
| Reading time on the manager page included the wait | `9121542` |
| The reader looked stopped during a long paper | `1b358f5` |
| Tilted pages were turned further instead of back; masked copies hid invoice figures or whole pages | `2c524b7`, `7251782` |
| Escalating closed the case and told nobody | `d5606cb` |
| O and 0 confused on English papers | `d5606cb` |
| One large case held up everyone | `213358d` |
| A planned restart used up a paper's tries | `213358d` |
| A finding about a replaced file stayed until the new copy was read | `55b690d` |
| The owner never saw what the officer asked for | `09a705d` |
| Older masked copies vanished after the masking rules improved | `09a705d` |
| Scanned PDFs lost spaces between words in the backup reader | `f590c27` |
| Help text confused a control's name: browser tests and reader image failed on GitHub | `59a4f35` |
| Cases from before the document reader could never have been approved | `ab5b838` |
| The new QR step could crash the reader when two papers were drawn at the same moment in one program. Found by GitHub; every PDF page is now drawn by one thread at a time | `e60373d` |
| The reader ran out of memory after 18 papers in a row and was killed (14:39 UTC). It restarted by itself and read the paper again; nothing was lost, one try was used | `e20371f`, retested: 19 papers in a row, steady at 1.78 GB, no restart |
| An automatic second reading always replaced the first, even when worse: on the sideways GST scan it wiped out the GSTIN, the name and the "QR differs" warning | `51bdc89`, retested on the preview: read twice, values and warning kept |

### Why GitHub showed failures
No test was changed, skipped or switched off to hide one.
| Versions | Cause | Fixed in |
|---|---|---|
| `e94589c`, `f590c27`, `09a705d` | the help text above | `59a4f35` |
| `fa4eb89`, `ab5b838`, `6d00c11`, `5506e51` | the crash while drawing PDF pages | `e60373d` |
| `23a03c1` | a rate-limit test depended on the clock | `9099395` |
| `1b358f5` | code style | next version |
| `2c524b7` (reader image) | a replaced invoice was not judged readable in time; not seen since the language fix | `d5606cb` |

## 7. Still open
**Open fault, cause not found: the site sometimes answers late just after it is opened**
- Seen on the test laptop with newly opened Edge and Chromium windows. Pages, or the answer to "Sign In", took between 2 and about 20 seconds.
  In the last comparison this hit 4 of 5 openings of the front page and 1 of 4 openings of the sign-in page. Two attempts to sign in
  by an automatic test failed because of it. Sign-in shows "One moment..." meanwhile and has no time limit of its own.
- Known: the browser sends the request at once. In one recorded case Vercel received it about 16 seconds later; in another the files
  arrived in small pieces with a silence of about 2 seconds.
- The live site was tried once in the same way: 0 of 5 openings late, against 2 of 5 on the preview (2.5 s and 1.1 s). Small numbers, and the
  preview alone sits behind Vercel's login check, so this hints at the preview only but does not prove it.
- One request for a masked copy also hung for over 25 seconds; repeated twice, it took 0.7 and 0.2 s.
- Not the cause: the database, or the processor being busy. Plain downloads of the same file were fine (34 of 34, slowest 0.56 s), and
  so was a window that had been open for a while (125 of 125 requests, slowest 0.26 s).
- Not known: whether it is this network, Vercel, or the ten files the front page loads at once. **Next step:** open the
  preview on another connection, such as a phone's mobile data, before the expo.

**Missing features**
- **Rejection.** An officer can approve, ask for more, or escalate; nobody can record "rejected". It needs a decision value, the owner's
  wording, reports, memory and figures in all three portals, and a rule for who may reject: about a day with tests, plus UI. Recommendation:
  not before the expo. Say that a refusal goes to a manager by escalation.
- **A branch choice**: section 2.
- **A manager cannot decide.** An escalated case is given back with instructions; the officer then decides.
- **No check with any government source.**

**Limits**
- **A long grainy scan holds up everyone.** The six-page grainy bank scan took 7.5 to 11 minutes on every version, 10 minutes on the newest;
  ordinary papers take 15 to 30 seconds. At the expo, use short, clean papers.
- One reader, one paper at a time. A crowd uploading together waits (sections 1 and 2). Cases now take turns, so one large case no longer
  blocks the rest. A second machine costs money and needs approval.
- Masking is on the safe side: item names, business names and most dates are hidden, Hindi and Gujarati papers almost fully, and some amounts on
  noisy scans. One grainy bank scan is withheld completely.
- AI wording is by fixed rules or sample logic. The Reply Assistant answers questions about status and missing papers well, and free
  questions ("why is my invoice wrong?") only with a general answer plus the list of what is needed.
- "Evaluation" on the manager page says "Not run": true, no evaluation is stored on the preview.

**Not tested:** real phones, Safari, Firefox, a screen reader, Google sign-in on the preview, any external AI model, a rehearsed rollback,
anything on production.

**Known on the live site now (`main`):** several people chatting at once can freeze it. Fixed on this branch only.

**Test data left on the preview:** accounts own01 to own10, docs1 to docs3, off1 to off4 and 48 cases.

## 8. Acceptance matrix

Tested on the deployed preview on 23 December unless "local" is named. "Script" means the same calls the website makes; "screen" means a real browser.

| Feature and expected result | What happened | Result | How |
|---|---|---|---|
| Sign in, wrong password, session kept after refresh, second tab | right result, but sometimes very late in a newly opened browser | **Pass with an open fault** (section 7) | screen |
| Expired session returns to the front page | as expected | Pass | local browser tests |
| Several applications, entity type, double click on Start | one application made | Pass | screen |
| Upload, view, replace | as expected; old version kept | Pass | screen, script |
| Remove a file | the server does it (other owners refused), but no screen has a button; a file can be replaced | Gap in the screen | script |
| Wrong type, empty, over 10 MB, damaged, same file twice, upload cut off, internet lost | each gives its own clear message; nothing is saved twice | Pass | screen |
| Clear explanation of a wrong total | the officer's reason reaches the owner with the file name | Pass | script |
| "Request more documents" tells the owner what is needed | said only "clearer or additional documents" | Fixed `09a705d`, retested | script |
| Two separate problems in one case | each asked for by itself; only the two new files read again | Pass | script |
| Old finding disappears, new one is found | both; the old one stayed visible until the new copy was read | Fixed `55b690d`, local test | script |
| Case returns to the same officer, both sides told | as expected | Pass | script |
| Officer sees masked papers only | as expected; another officer gets nothing | Pass | script |
| Officer opens an original | not possible in this version; only the owner can | By design | script |
| Correction by an officer | kept with name and reason; cannot overrule the file's own printed text | Pass | script |
| Copilot cites current papers only | as expected | Pass | script |
| No decision selected in advance; reason required | none selected, button off | Pass | screen |
| Approval | recorded, owner told, papers locked, report final, officer gets the place back, manager count rises | Pass | script |
| Approval by another officer, the owner, or on changed evidence | refused | Pass | script |
| More documents | case stays open, owner told | Pass | script |
| Rejection | does not exist | **Gap** | |
| Escalation | closed the case and nobody was told | Fixed `d5606cb`, retested: manager list and bell, reason kept, given back with a note, decided again | script, screen |
| Same decision clicked twice | recorded once | Pass | script |
| Manager figures equal the database | cases, jobs, officers' loads, decisions equal; audit chain unbroken | Pass | screen, database |
| Automatic assignment | by capacity, level and availability | Pass | script |
| Four specialists and supervisor | all ran and are recorded, in sample or rule mode | Pass, no AI model | script, database |
| Memory of earlier visits | shown as history, never as evidence, own business only | Pass | script |
| Safety gates | a mismatched PAN blocks approval; planted instructions are reported | Pass | script |
| Private values in anything officers or owners receive | none found: 29 papers, 4 cases, about 23 pages and answers each | Pass | script |
| Masked copies | no QR, text layer or metadata; looked at by eye | Pass, over-masks | by eye |
| Reader works without the laptop | read 29 papers while the laptop slept for 2.5 hours | Pass | database |
| Reader restarted on purpose | used up one of the paper's three tries | Fixed `213358d`, retested: a paper being read was handed to the new reader, still on its first try, and finished | database |
| Every owner and officer screen, desktop and phone size | no error, no sideways scrolling, nothing blank after refresh or Back | Pass | screen, Edge |
| Tests on GitHub (Python, web, browser) and the reader image, version `f691b10` and release branch `65e2ee3` | all passed | Pass | GitHub |
| Browser tests of the three portals, version `59a4f35` | 22 of 22 | Pass | local |
| Manager screens at phone size | as expected | Pass | local browser tests |

**Conclusion.** The workflow passes from upload to decision with made-up papers. It is not declared ready for the expo: the late answers in section 7
need a check on another network, the owner has to try all three roles, and production steps are not approved. Nothing here shows the
site is free of faults.
