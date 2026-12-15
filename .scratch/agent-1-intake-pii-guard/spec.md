# Agent 1: Intake & PII Guard — settled design

Status: ready-for-agent. Terms are in `GLOSSARY.md`; ADRs 0001 to 0004 hold the hard decisions.

## Scope
- Input: a Packet folder of `.txt`, `.json`, text-layer `.pdf`. No OCR; an image-only PDF Page is UNREADABLE_NEEDS_RESCAN. Other file types go to `skipped_files`.
- Classification is per Document; one Source file can yield several (Shop Act + Partnership Deed).
- Extractive only (ADR-0003): no cross-checks, checksums, registry lookups or missing-document verdicts.
- Deps added: `pydantic`, `pypdf`. LLM sits behind a client interface; a deterministic fake client keeps tests and CI offline.

## Redaction
- Mask Aadhaar, any PAN that is not the Business PAN, all phones, all emails. Never mask names (ADR-0001), the Business PAN, GSTIN, Udyam number or business address.
- Business PAN = the PAN on the PAN Document and the Udyam certificate, not decided by the PAN's letters.
- Pre-masked placeholders pass through and are counted as `pre_masked`, not `redacted`.
- Redaction log: counts per category, Document and Page, plus `{file, page, line|json_pointer}`. No raw digits, last-4 or hashes.
- Redaction never adds or removes lines.
- Fail closed (ADR-0004): re-scan before every LLM call; on a hit or crash, withhold the Document as REDACTION_FAILED.

## Extraction
- Citation: `{source_file, page, line}` for `.txt`/`.pdf`; `{source_file, page, json_pointer}` for `.json` (page 1 unless the JSON has pages).
- Grounding (ADR-0002): value must appear in the redacted text at its Citation, ignoring only case and whitespace; otherwise null and the Page is UNREADABLE_NEEDS_RESCAN.
- Every Field is always present with a status: `FOUND`, `NOT_PRESENT`, `UNGROUNDED`, `ON_UNREADABLE_PAGE`.
- Values stored as printed (trimmed). Dates become ISO `YYYY-MM-DD` only when unambiguous; an ambiguous date stays as printed with status `UNGROUNDED`.
- Values capped at 300 characters.

## UNREADABLE_NEEDS_RESCAN triggers
1. Page text empty or null, or the source marks it unreadable.
2. PDF Page with no text layer, or more than `NON_PRINTABLE_MAX_RATIO` non-printable/replacement characters.
3. Model-reported legibility below `LEGIBILITY_MIN`.
4. A Field on the Page fails grounding.

Named constants, in a single constants module, so they can be tuned on real packets:
- `LEGIBILITY_MIN = 0.80`
- `NON_PRINTABLE_MAX_RATIO = 0.30`

## Prompt injection
- Document text goes to the model as delimited data, with no tools and structured output only.
- Raw text is scanned for instruction-like phrases; a hit flags the Page `SUSPECTED_INJECTION`, with no stripping.

## Sanitized packet
- Top level: `schema_version`, `packet_id` (folder name), `status` (`COMPLETE` | `NEEDS_ATTENTION`), `documents[]`, `skipped_files[]`, `redaction_log`.
- Document: `type`, `source_file`, `pages[{page, status}]`, `fields{name: {value, status, citation}}`.
- No page text and no timestamp: identical input gives byte-identical output.
- Validated with pydantic before writing.

## CLI
`python -m finai.agent1 <packet_dir> --out <dir>`; default output `out/<packet_id>/sanitized_packet.json`, never inside `data/`.

| Exit | Meaning |
|------|---------|
| 0 | Handoff written, everything readable, nothing flagged |
| 1 | Handoff written, `NEEDS_ATTENTION` |
| 2 | Bad usage, or empty or missing packet folder |
| 3 | Internal error or schema validation failure; no handoff written |
