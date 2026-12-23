# New API pieces for the portals (23 December 2026)

For the UI team. Every item below works in the API on `integration/expo-redesign` and has tests. **No screen uses
them yet**; how they look is the UI team's decision. Existing fields and routes did not change, so current
screens keep working. Everything needs the usual `Authorization: Bearer` header.

## 1. Case Partner and earlier visits (officer)

`GET /api/officer/cases/{id}/workspace` now also has `case_partner`. The worker prepares it; no page waits for it.

```json
{
  "mode": "model | sample | deterministic | not_run",
  "written_by": "gemini",
  "prepared_at": "2026-12-23T09:00:00+00:00",
  "officer_questions": ["..."],
  "earlier_visits": [{"visit": "Visit 1", "at": "...", "outcome": "Passed on for escalation", "reason": "...", "findings": ["..."]}],
  "seen_before": [{"topic": "Invoice math", "now": "...", "before": "...", "visit": "Visit 1"}],
  "note": "Questions to ask, not a decision. Earlier visits are history, not current evidence."
}
```

- Show `mode` with the same badges as the brief (`MODE_LABEL` in `plain.ts`). Only `model` means an AI model wrote it.
- Keep `earlier_visits` visibly apart from the current findings, and show the note.
- Empty lists are normal: a first visit has no history. Only decided cases of the same owner's business appear.
- Owners never receive this object. Do not show it on an owner page.

## 2. Correcting a misread value (officer)

`POST /api/officer/applications/{id}/ai/corrections`

```json
{"document_id": "doc-...", "evidence_id": "doc-...:v1:p1:l6", "corrected_value": "8750", "reason": "10 to 500 characters"}
```

`document_id`, `evidence_id` and the current reading come from `GET /api/officer/applications/{id}/ai`
(`documents[].fields[]`). Answer:

```json
{"ok": true, "duplicate": false, "applies_to_checks": true, "note": "text to show the officer"}
```

- `applies_to_checks: false` means the file's own text says this, so it was not misread. Show `note`, and offer
  "Ask for a replacement" (`POST /api/officer/cases/{id}/documents/{doc}/request-replacement`).
- Reload the workspace afterwards: the checks and `approval` change at once.
- `approval.blockers` can contain a new code such as `corrected:invoice_math:1`. It works like every other
  `exception`: a tick box that must be acknowledged, plus a justification of at least 20 characters.
  `corrected_identity:...` is `hard`: approval is not possible.
- 404: not this officer's case. 409: already decided. 422: reason too short or value not accepted.

## 3. Report as a file

- Owner: `GET /api/owner/applications/{id}/report/download`
- Officer: `GET /api/officer/cases/{id}/report/download`

Both return one printable HTML file as an attachment. Because the token travels in a header, a plain link does not
work: fetch it, turn the response into a blob and save that, as the original-file download already does.

## 4. Copilot

The copilot can now answer "Was this business here before?" (new tool `list_earlier_visits`). `record_sources` then
contains `case_memory_chunks`; suggested label: "Earlier visits". No other change.

## Added after the redesign

- **Fair explanations** are now prepared by the worker for every case, from its current checks. They stay in
  `investigator.issues` of `GET /api/applications/{id}`. `citations` now hold evidence ids (`doc-...:v1:p1:l6`), which open like
  every other evidence link; a finding about a whole file cites its check id instead. `decider` starts with `rules only` when
  no model wrote them. They are empty while a replaced file is being read. Missing papers are not explained: they are
  in `missing_evidence`.
- **Corrections** in the workspace carry `document_id`.
- **Chat messages** (`GET /api/applications/{id}/chat`) carry `automatic: true` for a case update and `false` for an answer.
- **Wording:** "KYC Officer" everywhere; officers read "the other documents" instead of "your other documents".
- **Decision form:** nothing is selected at first, and "Record decision" needs a choice.
