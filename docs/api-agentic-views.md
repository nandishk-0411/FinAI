# Agentic case views API

All routes need `Authorization: Bearer <jwt>`. Every response passes the output gate (no raw
Aadhaar/phone/email; business PAN only under a `pan` key). Errors are `{"detail": "..."}`.
Owner routes: role `owner`, own applications only (anything else is **404**). Officer routes:
role `officer`, only cases explicitly assigned to that officer (unknown, unassigned and other
officers' cases are all **404**; managers and owners get **403**).

Stages (`stage`): `Received`, `Queued`, `Reading`, `Checking`, `Investigation`,
`Additional Documents Required`, `Officer Review`, `Completed`. They are derived from
processing jobs, document stages, assignment and decisions, never from timers.

Document check outcome (`status.code`): `waiting`, `reading`, `readable_consistent`
("Readable and consistent"), `team_review`, `clearer_copy`, `replace_required` ("Needs a clearer
copy"). It is **not** a KYC decision and never says "verified"; every document carries
`verification: "Not yet verified against an official source."`.

## Owner

### GET /api/owner/applications
```json
[{"application_id":"APP-1a2b3c4d","business_name":"Test Traders","stage":"Officer Review",
  "stage_slug":"officer_review","progress_percent":85,"documents":2,"outstanding_requirements":0,
  "assigned_officer":"Officer M. Officer","created_at":"...","updated_at":"..."}]
```

### GET /api/owner/applications/{id}/overview
```json
{"application_id":"APP-..","business_name":"..","stage":"Queued","stage_slug":"queued",
 "progress_percent":20,"journey_type":"full_onboarding",
 "stage_detail":{"stage":"Queued","slug":"queued","index":2,"of":8,"message":"Your files are waiting in line to be read."},
 "stages":[{"name":"Received","reached":true}],
 "assigned_officer":"Officer A. Sharma",
 "documents_detail":[{"document_id":"doc-..","filename":"pan.pdf","document_type":"PAN card","version":2,
   "uploaded_at":"..","size_bytes":1234,
   "status":{"code":"readable_consistent","label":"Readable and consistent","detail":".."},
   "verification":"Not yet verified against an official source.",
   "final_decision":"Not part of document checks. Only a bank officer decides.",
   "needs_replacement":false,"can_replace":true,"failure_reason":null,
   "history":[{"version":1,"filename":"pan.pdf","uploaded_at":"..","replaced_at":".."},
              {"version":2,"filename":"pan2.pdf","uploaded_at":"..","replaced_at":null,"current":true}]}],
 "progress_summary":{"text":"..","mode":"deterministic|local|live|unavailable","provider":"..","model":"..","note":null},
 "outstanding":[{"kind":"replace_document|provide_document|rescan_requested","document_id":"doc-..|null","message":"..","blocking":true}],
 "replacement_history":[{"filename":"pan.pdf","replaced_at":"..","replacement_document_id":"doc-.."}],
 "final_summary":{"available":false,"message":"Your case has not been decided yet."},
 "timeline":[{"stage":"queued","detail":"Waiting to be read.","at":"..","document_id":"doc-.."}],
 "pipeline_version":"ai-1.0.0","note":".."}
```
`progress_summary.mode` is honest: `deterministic` = template, `local`/`live` = a model wrote it
(validated), `unavailable` = a configured model failed and the template is shown.

### GET /api/owner/applications/{id}/summary
Once decided: `{"available":true,"outcome":"APPROVE|ESCALATE_HARD_FAIL","message":"..","next_steps":"..","recorded_at":"..","reviewed_by":"Officer A. Sharma","documents_reviewed":[{"document_id":"..","filename":"..","check_outcome":"Readable and consistent","verification":"Not yet verified against an official source."}],"note":".."}`.
Before: `{"available":false,"message":"Your case has not been decided yet."}`.

### POST /api/owner/applications/{id}/documents/{doc_id}/replace
`multipart/form-data`, field `file`. Replaces exactly that document; the old version is kept as
history, the AI pipeline re-runs for the new file only. 200:
`{"replaced_document_id":"doc-old","document_id":"doc-new","filename":"pan2.pdf","stage":{"stage":"Queued",...},"message":"Replacement received. We will read it now."}`.
404 unknown/foreign document or application; 403 non-owner; 409 identical file already present or
case decided; 413/415/422 from the upload validator.

### GET /api/owner/applications/{id}/chat  ·  POST same path
`POST {"message":"What happens next?"}` → `{"message":{..},"reply":{..},"escalated":false}`;
`GET` → `[{"id","audience":"owner","sender_role":"owner|assistant|officer","body","is_draft":false,"escalated_to_officer":false,"citations":[],"created_at"}]`.
Personal numbers in the message → 422. Unsent officer drafts are never shown.

### GET /api/owner/applications/{id}/report
Customer view of the KYC report (see Report below).

## Officer

### GET /api/officer/inbox
```json
{"officer":{"display_name":"Officer M. Officer","staff_level":"credit_officer","branch":null},
 "workload":{"assigned_total":3,"open":2,"pending_review":1,"exceptions":1,"awaiting_customer":1,
   "completed":1,"unassigned_waiting_in_system":4,"active_officers":5},
 "pending_reviews":[<item>],"exceptions":[<item>],"cases":[<item>]}
```
`<item>`: `{"application_id","business_name","stage","status","documents","exceptions","needs_replacement","awaiting_customer","pending_review","decided","last_decision","ai_status","submitted_at","updated_at"}`.
Counts come from the database; only explicitly assigned cases are listed.

### GET /api/officer/cases/{id}/workspace
Keys: `application`, `stage`, `flags{exceptions,needs_replacement,failed_jobs}`, `documents[]`
(`document_id, filename, mime_type, type, version, uploaded_at, sha256, stage, check_outcome,
verification, reading{status,pages,reasons,warnings}, findings[{kind,status,detail,evidence}],
job, masked_view_url, previous_versions[{version,document_id,filename,sha256,type,uploaded_at,replaced_at,reading_summary}]`),
`ai_brief` (stored briefing), `ai_status{status,mode,provider,model}`, `checks`, `exceptions`,
`missing_document_types`, `evidence_references[{evidence_id,document_id,doc_type,version,field,value,page,line,bbox,method,reading_uncertainty,verification,suspected_injection}]`,
`replacement_requests`, `replacement_history`, `customer_communication` (sent messages),
`customer_drafts`, `decision`, `document_replacement_requests`, `corrections`, `jobs`,
`pipeline_version`, `human_review_required`.

**`decision`** is `null` until an officer decides, then exactly
`{"outcome": "APPROVE|REQUEST_RESCAN|ESCALATE_HARD_FAIL", "at": "<iso>", "by": "<officer name>", "reason": "<text>"}`
for the latest decision. `reason` is the officer's recorded wording (identifier-masked) and is
**officer-visible only** for `APPROVE` and `ESCALATE_HARD_FAIL`: no owner endpoint (`overview`, `summary`,
`report`, chat) returns it. **Changed 23 December 2026:** for `REQUEST_RESCAN` it is the request itself, so the owner
gets it word for word as an `outstanding` item and a notification. Wording that fails the owner-safety gates
(identifiers, promises, internal terms) is replaced by "Your KYC officer asked for clearer or additional documents."

An escalated case is **not** closed (also changed 23 December 2026): `decided` stays false, `escalated` is true, the stage is
"Officer Review" and the officer gets 409 on a new decision until a manager gives the case back with a note
(`POST /api/manager/ops/applications/{id}/reassign`; the same officer is allowed then).

**`documents[].reading`** is `{status, state, pages, reasons, warnings}`. `status` is the extraction
status (`readable`, `needs_review`, `unreadable`, ...) and stays `null` for a document that has not
been read yet (unchanged, so existing clients keep working). `state` is always a string: it equals
`status` when one exists and is `"not_read"` otherwise. Prefer `state` in new code.

**`document_replacement_requests`**: `[{request_id, document_id, filename, reason, requested_by, at,
status}]` for requests made with the endpoint below; `status` is `pending` while that document is
still the current version and `replaced` after the owner replaced it.

### POST /api/officer/cases/{id}/documents/{doc_id}/request-replacement
Body `{"reason": "<10 to 300 characters>"}`. Only the officer the case is assigned to (everyone
else, including other officers, gets 404 `Unknown case.`; owners and managers 403). It asks the owner to
replace exactly ONE current document:
* the reason is trimmed and whitespace-collapsed; missing or out-of-bounds reasons are 422; wording that
  fails the Communication Agent gates (identifiers, approval promises, internal terms) is 422 and
  nothing is stored or sent;
* 404 unknown document, 409 for a document that was already replaced or for a decided case;
* the owner receives a published chat message that names the document (type label and filename) and
  the reason, plus a notification of kind `officer_replacement_request`;
* the case moves to the owner stage `Additional Documents Required`; that document's status becomes
  `replacement_requested` / `needs_replacement: true` and appears in `outstanding`; replacing the
  document resolves the request;
* audited as `document.replacement_requested` (target = document id; details application, request id,
  reason);
* idempotent per (document, normalised reason): a repeat returns `{"duplicate": true, ...}` without a
  second message, notification or audit entry. A different reason is a new request.

Response: `{"duplicate": false, "request_id", "document_id", "reason", "message_id", "disposition":
"published"}`.

### GET /api/officer/cases/{id}/documents/{doc_id}/masked
Returns **bytes** of a server-generated redacted derivative (`application/pdf`, `image/png`, or
masked `text/plain`): image-only, sensitive areas painted into the pixels, no text layer, no
metadata. Headers: `X-Masked-Derivative: 1`, `X-Withheld-Pages: 2,3` (pages whose text positions
were unknown and were blacked out), `Cache-Control: no-store`. Never the original. Audited as
`document.masked_view`. Originals remain the separate ADR-0020 action
`GET /api/officer/applications/{app}/documents/{doc}/content`.

### POST /api/officer/cases/{id}/copilot
Request `{"message":"Which documents disagree on the PAN?"}` (1–1000 chars, no personal numbers).
```json
{"id":"cpm-..","question_id":"cpm-..","answer":"..","citations":[{"evidence_id":"doc-..:v1:p1:l3","document_id":"doc-..","type":"pan_card","page":1,"field":"pan","text":"PAN: [PAN]"}],
 "record_sources":["ai_case_results"],"insufficient_evidence":false,
 "mode":"model|deterministic|sample|unavailable","provider":"","model":"","note":null,
 "tools_used":["search_case_evidence"],
 "flags":["fabricated_citation_dropped","forbidden_tool_blocked","cross_case_argument_dropped","instruction_like_text_ignored","decision_language_removed","draft_note_rejected","model_unavailable"],
 "draft_id":null,"human_review_required":true}
```
If there is no valid citation and no record source, `answer` is "I could not find enough
evidence in this case's documents to answer that." and `insufficient_evidence` is true.
`draft_id` is set when the copilot created an **unsent** customer draft (send/edit via
`PUT/POST /api/applications/{id}/chat/{msg_id}[/send]`).

### GET /api/officer/cases/{id}/copilot
`{"application_id":"..","messages":[{"id","role":"officer|assistant","body","citations":[],"tools":[],"mode","provider","model","flags":[],"created_at"}]}` (this officer's history only).

### GET /api/officer/cases/{id}/report · POST /api/officer/cases/{id}/report/refresh
Officer view of the report; `refresh` forces a new version.

## Report
Persisted in `kyc_reports` (versions). Generated at decision, refreshed on document replacement,
and regenerated on read when stored facts changed. Officer view keys: `view:"officer"`, `report_id`,
`version`, `status:"interim|final"`, `application`, `assigned_officer`, `documents[]` (with
`previous_versions`), `document_checks`, `reading_limitations[{document_id,pages[{page,method,mean_confidence,quality,languages}],...}]`,
`verification{externally_verified:false,sources[{source,performed,proves}],unverified_items[]}`,
`discrepancies`, `issues{unresolved,resolved}`, `replacement_history`, `agent_recommendations`,
`evidence_references`, `decision`, `decision_history`, `narrative{text,mode,provider?,model?,note?}`,
`provenance{pipeline_version,investigator_mode,investigator_provider,investigator_model,generated_at}`.
Customer view keys: `view:"customer"`, `report_id`, `version`, `status`, `application{id,business_name,submitted_at,stage,assigned_officer}`,
`documents[{document_id,filename,version,uploaded_at,check_outcome,verification,needs_replacement}]`,
`outstanding_requirements`, `replacement_history[{filename,replaced_at}]`, `summary`, `final_summary`,
`note`, `generated_at`. It never contains check kinds, discrepancy text, evidence ids, hashes,
officer reasons, risk wording or model/provider names.
