# 02: Reader, document splitter, pluggable extraction client and grounding checker

Status: ready-for-agent
Type: task
Blocked by: 01

Spec: [spec.md](../spec.md), sections "Input rules", "LLM client", "Fields and statuses", "Grounding", "Date rules". Decisions: ADR-0002, ADR-0003. Heaviest ticket: if it overruns, move the date rules to ticket 03.

## What to build
`src/finai/agent1/ingest.py`, `llm.py`, `extract.py`. Adds `pypdf` and `pydantic` to `pyproject.toml` dependencies.

- **Reader:** top-level files of a packet folder, hidden files ignored. `.txt` is one Page. `.json` is one Page, or the Pages of a top-level `pages` array with `page` numbers. `.pdf` is one Page per PDF page from the text layer. Other extensions go to skipped as `UNSUPPORTED_EXTENSION`; unreadable or unparseable files as `UNPARSEABLE`. Output feeds ticket 01's input shape.
- **UNREADABLE_NEEDS_RESCAN** (deterministic rules): empty or null text, source marked unreadable (as `utility_bill.json` page 2), PDF page with no text layer, or non-printable ratio above `NON_PRINTABLE_MAX_RATIO`. Model-reported legibility below `LEGIBILITY_MIN` also marks the Page.
- **Client:** `LLMClient` protocol with `extract(request) -> response`. `ExtractionRequest`: `source_file`, redacted Pages, expected-fields table. `ExtractionResponse`: segments (`type`, `scope`, per-field value and citation), per-Page `legibility`. `FakeLLMClient(responses)` is deterministic, keyed by `source_file`, raises on an unknown file, and records every request in `.calls`.
- **Splitter:** each segment becomes one Document, scoped by JSON-pointer prefix or line range. `shop_act_partnership_deed.json` yields `SHOP_ACT_LICENCE` and `PARTNERSHIP_DEED`. Unknown type becomes `UNKNOWN`.
- **Grounding:** value must appear in the redacted text at its citation (cited line for `.txt` and `.pdf`, cited pointer's string for `.json`) after case-folding and whitespace collapsing only. Failure sets the Field `UNGROUNDED` with null value and the Page `UNREADABLE_NEEDS_RESCAN`. One ungrounded signatory name fails the whole `authorized_signatories` Field. A Field on an unreadable Page is `ON_UNREADABLE_PAGE`. Values are capped at `MAX_VALUE_LEN`.
- **Dates:** grounding runs on the printed value, then ISO (`2026-11-30`) and month-name forms become `YYYY-MM-DD`. Any numeric non-ISO form (`03/04/26`) stays as printed, status `UNGROUNDED`, Page left readable.
- Every expected Field for a Document type is always present with a status. Expected-fields table is in the spec.

## Acceptance criteria
- [ ] All six synthetic packets read without error; counts of Pages and skipped files match the fixtures (packet 06 utility bill has 2 Pages).
- [ ] `utility_bill.json` page 2 is `UNREADABLE_NEEDS_RESCAN`; page 1 is readable.
- [ ] Combined shop-act file splits into two Documents, both citing `shop_act_partnership_deed.json`.
- [ ] Citations carry `{source_file, page, line}` for text and PDF, `{source_file, page, json_pointer}` for JSON, with `page` 1 for unpaged JSON.
- [ ] Grounding: a correct value passes; a value differing only in case or whitespace passes; a value differing in any other way is `UNGROUNDED` and its Page is unreadable.
- [ ] `03/04/26` stays as printed and `UNGROUNDED`; `30 Nov 2026` becomes `2026-11-30`.
- [ ] No request recorded by the fake contains raw phone, email or Aadhaar text from packet 06.
- [ ] A text-only PDF fixture is read page by page; an image-only PDF page is `UNREADABLE_NEEDS_RESCAN`.
- [ ] `ruff check . && pytest` pass.

## Out of scope
The Pydantic output schema, the CLI, and any real LLM vendor client.
