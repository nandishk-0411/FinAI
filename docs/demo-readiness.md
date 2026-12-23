# Demonstration readiness (22 December 2026)

**Ready for a local demonstration. Not yet a hosted website.**

## Proven with real models

One journey, run through the API with Docling and `gemini-3.5-flash-lite` on freshly generated scans with random
names and figures (seed 549882). 27 of 27 Gemini calls succeeded.

| Step | Result |
|---|---|
| Upload scanned PNG and PDF | accepted in about 0.3 s; the worker read them in the background |
| Checks | found the invoice total mismatch (7200 against 8200) and the unreadable GSTIN copy |
| Officer assignment | automatic |
| Customer chatbot | named the file that needs a clearer copy |
| Officer Copilot | cited the three invoice lines |
| Case Partner | asked only about items in the case |
| Replacement upload | reprocessed; nothing outstanding afterwards |
| Final report | written by Gemini; says nothing is verified against official sources |
| Officer approval | works when the evidence version is sent, as the officer screen does (checked offline) |

The same journey has since passed clicked through in the browser; see [live-gemini-test.md](live-gemini-test.md).

## Start it

Once, in the repository root: `.env` holds `GEMINI_API_KEY=...`; Docling models and Tesseract are installed
([docling-setup.md](docling-setup.md)); `npm install` has run in `web` (the script does it if not).

```powershell
.\scripts\start-demo.ps1
```

Open http://127.0.0.1:5173. Register a Business Owner, and a KYC Officer with invite code `OFFICER-INVITE-DEV`
(demo mode only). Register the officer **before** the owner uploads, so there is someone to assign.
The manager account is `manager@kycbot.test`; its password is printed by the API window on first start.

## Demonstration documents

[demo-documents/](demo-documents) (all invented). New random set at any time:

```powershell
.\.venv\Scripts\python.exe scripts\make_demo_documents.py demo_documents
```

1. Owner: create an application, upload `invoice_with_problems.png` and `partnership_deed.pdf`.
2. Wait for "Needs a clearer copy"; ask the chat "What do you still need from me?".
3. Officer: open the case, view the masked copy, ask the copilot "Which figures on the invoice disagree?".
4. Owner: replace the invoice with `invoice_corrected.png`.
5. Officer: reload, open the report, record the decision.

## Know before presenting

* The first document after starting the worker takes 30 s or more while Docling loads.
* Free Gemini is rate limited and sometimes overloaded. The site then says AI is unavailable and retries;
  it does not substitute sample answers.
* **Synthetic documents only.** Google may use and read free-tier inputs.
* Local data is in SQLite (`data/finai.db`), not Supabase.

## Still needed for the hosted site

1. Apply the migrations to a Supabase project (tested on a local PostgreSQL only). Needs your approval.
2. Build the worker image and choose a host with about 2 GB RAM. Likely costs money; needs your approval.
3. Deploy the web app and API, then run this journey against the hosted site.
4. Before real customer documents: a paid or private AI provider whose terms allow it, and your written approval.
5. The UI/UX redesign your professor asked for.
