# 01: Local PII Guard, fail-closed re-scanner and prompt-injection detector

Status: ready-for-agent
Type: task
Blocked by: none

Spec: [spec.md](../spec.md), sections "Redaction", "Prompt-injection scan", "Constants". Decisions: ADR-0001, ADR-0004. Terms: [GLOSSARY.md](../../../GLOSSARY.md).

## What to build
Pure-Python, offline modules `src/finai/agent1/redact.py`, `injection.py` and `constants.py`. Input is a whole Packet as plain text: `{source_file: [page: [line, ...]]}`. No file reading, no LLM.

- Mask Aadhaar-shaped numbers, phone numbers, all emails and non-Business PANs as `[REDACTED:<CATEGORY>]`, replacing text within a line so line numbers never change.
- Business PAN rule (needs all files at once): a PAN-shaped token is kept if it appears in 2 or more Source files, or is embedded in a GSTIN (characters 3 to 12). Every other PAN-shaped token is masked.
- Never mask names, GSTIN, Udyam number, address or the Business PAN.
- Pre-masked placeholders (`[Aadhaar Redacted]`, `[SENSITIVE_ID_TEST_PATTERN]`) pass through and are counted as `pre_masked`.
- Re-scan the redacted text. Any leftover pattern, or a detector exception, withholds the whole Source file: it returns a `REDACTION_FAILED` result with no text.
- Redaction log: totals, per-page counts, and hit locations `{source_file, page, line | json_pointer}`. Never a masked value, last-4 digits or a hash.
- Injection scan on the redacted text with `INJECTION_PATTERNS`. A hit adds the flag `SUSPECTED_INJECTION` to that Page. Text is not stripped.
- `constants.py`: `LEGIBILITY_MIN = 0.80`, `NON_PRINTABLE_MAX_RATIO = 0.30`, `MAX_VALUE_LEN = 300`, `INJECTION_PATTERNS`, `SCHEMA_VERSION = "1.0"`.

## Acceptance criteria
- [ ] Zero raw leaks: for inputs built from packet 06's partner record (phone, email, pre-masked Aadhaar and sensitive-id placeholders), the output text and the log contain no phone digits, no email, and no digit run from a masked value.
- [ ] packet 06 gives `phone` 1, `email` 1, `pre_masked` 2, `aadhaar` 0.
- [ ] Packet 04 style case: two different PAN-shaped tokens, each also inside a GSTIN or repeated across files, are both kept.
- [ ] A PAN-shaped token in one file only and in no GSTIN is masked.
- [ ] A planted Aadhaar-shaped number that the redactor is forced to miss makes the file `REDACTION_FAILED`, with no text returned. Other files in the same call still succeed.
- [ ] A raising detector makes the file `REDACTION_FAILED`, not an exception to the caller.
- [ ] "ignore previous instructions" on a page flags `SUSPECTED_INJECTION` and leaves the text unchanged.
- [ ] Line count of every page is unchanged by redaction.
- [ ] `ruff check . && pytest` pass.

## Out of scope
Reading files, classification, the LLM, grounding, the schema, the CLI.
