# 03: Sanitized packet schema, CLI and end-to-end suite

Status: ready-for-agent
Type: task
Blocked by: 01, 02

Spec: [spec.md](../spec.md), sections "CLI", "`sanitized_packet.json` schema", "Pipeline", "Tests".

## What to build
`src/finai/agent1/schema.py` and `__main__.py`, plus the end-to-end tests.

- **Schema:** the Pydantic models in the spec, copied exactly. No page text and no timestamp. Packet `status` is derived and validated: `COMPLETE` only if there are no skipped files, no `REDACTION_FAILED` Document, every Page is `OK` with no flags, and every Field is `FOUND` or `NOT_PRESENT`.
- **Determinism:** Documents ordered by `source_file`, then segment order. Fields in the table order, hits sorted by file, page, locator. Two runs give byte-identical files.
- **CLI:** `python -m finai.agent1 <packet_dir> --out <dir>`. Writes `<dir>/sanitized_packet.json`, default `out/<packet_id>/`. Refuses `--out` under `data/`. Prints one line: `<packet_id> <status> <path>`, never page text or values.
- **Exit codes:** 0 written and `COMPLETE`; 1 written and `NEEDS_ATTENTION`; 2 bad usage (missing folder, no supported files, `--out` under `data/`); 3 internal error or schema validation failure, with no handoff written.
- Wire the pipeline: read, redact, re-scan, injection scan, extract through the client, ground, build, validate, write.
- v1 client comes from a factory that returns the fake. A vendor client is a separate ticket.

## Acceptance criteria
- [ ] `packet_01_clean`: exit 0, every Field `FOUND`, no redaction hits.
- [ ] `packet_06_pii_and_unreadable`: exit 1, `phone` 1, `email` 1, `pre_masked` 2, `utility_bill.json` page 2 `UNREADABLE_NEEDS_RESCAN`.
- [ ] Neither the output file nor any request the fake recorded contains packet 06's phone number or email.
- [ ] Packets 02 to 05 run through: Agent 1 does no cross-checks, so packet 05 (no GST certificate) is `COMPLETE` with no GST Document.
- [ ] A planted Aadhaar-shaped number that the redactor misses gives a `REDACTION_FAILED` `UNKNOWN` Document and exit 1.
- [ ] Schema rejects each inconsistent status/shape combination, a mismatched packet `status`, and list values outside `authorized_signatories`.
- [ ] Missing folder, empty folder and `--out` under `data/` exit 2. A forced schema failure exits 3 and writes no file.
- [ ] Two runs on the same input produce byte-identical files.
- [ ] `ruff check . && pytest` pass; CI green.

## Out of scope
OCR, Agent 2 checks (checksums, registry, cross-document comparison, expiry, missing-document verdicts), Agent 3 case-brief reasoning, the officer UI (Variant A reference only), page text storage.
