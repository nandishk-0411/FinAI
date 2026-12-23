# Live Gemini test through the website (22 December 2026)

Local stack: built website, API, separate Docling worker, SQLite, `gemini-3.5-flash-lite` (free tier).
Every run used freshly generated synthetic documents with random names and figures. Driven by
`web/e2e-live/journey.spec.ts` in Chromium. Not hosted, not on Supabase.

## Result

The final run, on the frozen code, **passed all 12 steps in one go**: upload, Docling reading, masking,
Gemini analysis, automatic officer assignment, owner progress and requirements, masked copy and
copilot, replacement request, replacement and reprocessing, officer decision, owner outcome, manager
activity.

## Genuine model execution (final run)

* 39 model calls: 33 answered, 2 "busy" (503), 4 rate limited (429). No personal name was in any
  request. When rate limited the site said "AI unavailable" and showed a plain summary.
* Supervisor: 7 actions recorded as chosen by the model (assign, prepare report, route, complete).
  The manager page also counts rule-based steps separately.
* Investigator: completed live. Copilot: used the `list_discrepancies` tool through the MCP gateway
  and cited 3 invoice lines (quantity, rate, total) for the wrong total; checked against the
  generated figures.
* Chatbot: named the file that needed a clearer copy.
* Masked deed: both partner names painted out, business PAN readable, no text layer
  ([screenshots](screenshots/live-gemini)). The PDF panel is blank in the headless screenshot; the
  served file was rendered and checked separately.

## Bugs found by this test and fixed

1. The worker held a database write lock during each model call: saves and replacement uploads
   failed with "database is locked".
2. The owner's automatic re-check ran OCR and agents inside the upload's web request and returned an
   error.
3. A late step put an already read replacement back to "Waiting to be read".
4. The investigator reported a masked PAN as "a placeholder instead of a valid number".
5. The owner's progress note announced a "loan officer" and said all necessary documents had arrived.

Scripted models answer instantly and politely, so no earlier test could see these.

## Still wrong in the interface (not fixed; for the redesign)

* Owner: the officer shows as "Officer: Officer D. Officer".
* Owner: a replaced invoice stays "Document type being identified".
* Owner: activity list repeats lines and some have no file name.
* Replacement upload waits about 14 s, and a new upload can take 10 to 30 s to appear, because the
  web request waits for model-written text.
* Officer: no button to request a replacement (only editing a drafted message).
* Officer: owner wording ("your other documents"); summaries can say `PERSON_A` or `CASE_1`.
* Right after a replacement, approval is blocked until reading finishes, with little explanation.
* AI answers vary between runs; treat them as drafts for the officer.
