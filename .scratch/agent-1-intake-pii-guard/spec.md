# Spec: Agent 1, Intake & PII Guard

Status: ready-for-agent. Supersedes the earlier draft of this file.

Vocabulary: [GLOSSARY.md](../../GLOSSARY.md). Decisions: [ADR-0001](../../docs/adr/0001-signatory-names-reach-external-llm.md), [0002](../../docs/adr/0002-drop-ungrounded-extractions.md), [0003](../../docs/adr/0003-agent-1-is-extractive-only.md), [0004](../../docs/adr/0004-fail-closed-per-document-redaction.md). UI verdict: [prototype-verdict.md](prototype-verdict.md).

**Job:** read a Packet of text-only Source files, redact Personal identifiers locally, have an LLM classify and extract Fields from the redacted text, check every value against that text, and write one `sanitized_packet.json` for Agent 2.

## Late decisions

1. **Business PAN, settled.** Redaction runs before classification, so Q8's "the PAN on the PAN Document and Udyam certificate" cannot be used directly. A PAN-shaped token is the Business PAN, and is kept, if it appears in 2 or more Source files, or is embedded in a GSTIN (characters 3 to 12). Every other PAN-shaped token is masked. `shortcut:` a PAN in one file only and in no GSTIN is masked, so its Field is NOT_PRESENT; revisit on real packets. This replaces Q8's wording.
2. **Real LLM client.** v1 ships the interface and the fake only. A vendor client is a separate ticket, since it needs a key and a data-handling sign-off.

## CLI

`python -m finai.agent1 <packet_dir> --out <dir>`

- Writes `<dir>/sanitized_packet.json`. Default `--out` is `out/<packet_id>/`, where `packet_id` is the folder name. Writing under `data/` is refused.
- Prints one line to stdout: `<packet_id> <status> <path>`. It never prints page text or raw values.

| Exit | Meaning |
|------|---------|
| 0 | Handoff written, status `COMPLETE` |
| 1 | Handoff written, status `NEEDS_ATTENTION` |
| 2 | Bad usage: missing folder, no supported files, or `--out` under `data/` |
| 3 | Internal error or schema validation failure; no handoff written |

## Input rules (text-only v1)

- Reads the top level of the folder only; hidden files are ignored.
- `.txt`: one Page. `.json`: one Page, unless the file has a top-level `pages` array of objects with a `page` number (as `utility_bill.json` does). `.pdf`: one Page per PDF page, read from the text layer with `pypdf`.
- Other extensions go to `skipped_files` as `UNSUPPORTED_EXTENSION`. A file that cannot be read or parsed goes there as `UNPARSEABLE`. Any skipped file makes the packet `NEEDS_ATTENTION`.
- A Page is UNREADABLE_NEEDS_RESCAN if it has empty or null text, or is marked unreadable in the source, or is a PDF page with no text layer or with more than `NON_PRINTABLE_MAX_RATIO` non-printable or replacement characters (see Constants).
- **Splitting:** classification returns one or more segments per Source file, each with a type and a scope (a JSON pointer prefix, or a line range). Each segment becomes one Document, so `shop_act_partnership_deed.json` yields a `SHOP_ACT_LICENCE` and a `PARTNERSHIP_DEED`. An unrecognised type becomes `UNKNOWN`.

## Pipeline

1. Discover files, read Pages, apply the unreadable rules above.
2. **Redact** each Page's raw text, then **re-scan** the redacted text. Any leftover pattern, or a detector crash, withholds the whole Source file (see Redaction).
3. Scan the redacted text for injection phrases and flag the Page.
4. Send redacted, delimited text to the LLM client for classification and extraction.
5. Ground every value, normalise dates, apply the legibility rule.
6. Build the model, validate it with Pydantic, write it. Any failure exits 3.

## Redaction (fail closed, local, counts only)

- Runs in plain Python before any LLM call. Names, GSTIN, Udyam number, business address and the Business PAN are never masked.
- Masks Aadhaar-shaped numbers (12 digits, optionally in groups of 4), phone numbers (optional `+91` or `0`, then 10 digits with optional spaces or hyphens, any leading digit), all email addresses, and PAN-shaped tokens that are not the Business PAN. Each becomes `[REDACTED:<CATEGORY>]`.
- Pre-masked placeholders (`[Aadhaar Redacted]`, `[SENSITIVE_ID_TEST_PATTERN]`) pass through and count as `pre_masked`.
- Redaction replaces text within a line, so line numbers never change.
- **Fail closed (ADR-0004):** a Source file that fails the re-scan is withheld whole. It is not sent to the LLM and appears as one Document of type `UNKNOWN` with status `REDACTION_FAILED` and no fields. Other files still run. This refines ADR-0004, because Document boundaries are not known before classification.
- `redaction_log` holds counts and locations only. It never holds a masked value, last-4 digits, or a hash.

## LLM client

```python
class LLMClient(Protocol):
    def extract(self, request: ExtractionRequest) -> ExtractionResponse: ...
```

- `ExtractionRequest`: `source_file`, redacted Pages (`page`, `lines`), and the expected-fields table below.
- `ExtractionResponse`: segments, each with `type`, `scope`, per-field `value` and citation, and a `legibility` between 0 and 1 for each Page.
- `FakeLLMClient(responses: dict[str, ExtractionResponse])` is deterministic and keyed by `source_file`. It raises on an unknown file and records every request in `.calls`, so tests can assert that nothing unredacted reached it. CI never calls a real model.
- The request wraps text in clear delimiters. The model gets no tools and must return structured output.

## Fields and statuses

Every expected Field for a Document type is always present, with one status.

| Type | Expected fields |
|------|-----------------|
| PAN | `legal_name`, `pan` |
| GST_CERTIFICATE | `legal_name`, `trade_name`, `gstin`, `business_address` |
| UDYAM | `trade_name`, `pan`, `udyam_number`, `business_address` |
| SHOP_ACT_LICENCE | `issue_date`, `expiry_date` |
| PARTNERSHIP_DEED | `legal_name`, `trade_name`, `business_address`, `authorized_signatories` |
| UTILITY_BILL | `business_address`, `issue_date` (the bill date) |
| UNKNOWN | none |

Statuses: `FOUND`, `NOT_PRESENT`, `UNGROUNDED`, `ON_UNREADABLE_PAGE`.

## Grounding (ADR-0002)

- A value is grounded if, after case-folding and collapsing whitespace on both sides, it appears in the redacted text at its citation: the cited line for `.txt` and `.pdf`, the cited pointer's string for `.json`.
- Nothing else is tolerated. If a value is not grounded, the Field is `UNGROUNDED` with a null value, and the Page becomes UNREADABLE_NEEDS_RESCAN. For `authorized_signatories`, one ungrounded name fails the whole Field.
- A Field the model places on an unreadable Page is `ON_UNREADABLE_PAGE` with a null value.

## Date rules

- Grounding runs on the value as printed, then dates are normalised.
- ISO (`2026-11-30`) and month-name forms (`30 Nov 2026`) become `YYYY-MM-DD`.
- Any numeric non-ISO form (`03/04/26`) stays as printed, with status `UNGROUNDED` and the Page left readable. Agent 1 never guesses day versus month, and never expands two-digit years.

## Prompt-injection scan

- Case-insensitive patterns in `INJECTION_PATTERNS`, for example "ignore previous instructions", "disregard the above", "you are now", "reveal the system prompt".
- A hit adds the flag `SUSPECTED_INJECTION` to that Page. The text is not stripped or acted on, and the Page still goes through extraction. Grounding and the 300-character value cap are the second defence.

## Constants

In `src/finai/agent1/constants.py`:

- `LEGIBILITY_MIN = 0.80`
- `NON_PRINTABLE_MAX_RATIO = 0.30`
- `MAX_VALUE_LEN = 300`
- `INJECTION_PATTERNS`
- `SCHEMA_VERSION = "1.0"`

A Page whose model-reported legibility is below `LEGIBILITY_MIN` is UNREADABLE_NEEDS_RESCAN.

## `sanitized_packet.json` schema

No page text and no timestamp. Output is byte-identical for identical input: Documents are ordered by `source_file`, then segment order; `fields` follow the order in the table above; hits are sorted by file, page, then locator.

```python
# src/finai/agent1/schema.py
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

DocumentType = Literal[
    "PAN", "GST_CERTIFICATE", "UDYAM", "SHOP_ACT_LICENCE",
    "PARTNERSHIP_DEED", "UTILITY_BILL", "UNKNOWN",
]
FieldName = Literal[
    "legal_name", "trade_name", "pan", "gstin", "udyam_number",
    "business_address", "issue_date", "expiry_date", "authorized_signatories",
]
FieldStatus = Literal["FOUND", "NOT_PRESENT", "UNGROUNDED", "ON_UNREADABLE_PAGE"]
PageStatus = Literal["OK", "UNREADABLE_NEEDS_RESCAN"]
PageFlag = Literal["SUSPECTED_INJECTION"]
DocumentStatus = Literal["OK", "REDACTION_FAILED"]
PacketStatus = Literal["COMPLETE", "NEEDS_ATTENTION"]
HitCategory = Literal[
    "aadhaar", "phone", "email", "non_business_pan", "pre_masked", "rescan_hit",
]
Text = Annotated[str, StringConstraints(max_length=300)]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Citation(Strict):
    source_file: str
    page: int = Field(ge=1)
    line: int | None = Field(default=None, ge=1)   # .txt and .pdf
    json_pointer: str | None = None                # .json

    @model_validator(mode="after")
    def _one_locator(self):
        if self.line is not None and self.json_pointer is not None:
            raise ValueError("line and json_pointer are mutually exclusive")
        return self


class ExtractedField(Strict):
    value: Text | list[Text] | None
    status: FieldStatus
    citation: Citation | None

    @model_validator(mode="after")
    def _status_matches_shape(self):
        c = self.citation
        located = c is not None and (c.line is not None or c.json_pointer is not None)
        ok = {
            "FOUND": self.value is not None and located,
            "NOT_PRESENT": self.value is None and c is None,
            "UNGROUNDED": c is not None,
            "ON_UNREADABLE_PAGE": self.value is None and c is not None,
        }[self.status]
        if not ok:
            raise ValueError(f"field shape does not match status {self.status}")
        return self


class Page(Strict):
    page: int = Field(ge=1)
    status: PageStatus
    flags: list[PageFlag] = Field(default_factory=list)


class Document(Strict):
    type: DocumentType
    source_file: str
    status: DocumentStatus
    pages: list[Page]
    fields: dict[FieldName, ExtractedField]

    @model_validator(mode="after")
    def _checks(self):
        if self.status == "REDACTION_FAILED" and self.fields:
            raise ValueError("a withheld document has no fields")
        for name, f in self.fields.items():
            if isinstance(f.value, list) != (name == "authorized_signatories" and f.value is not None):
                raise ValueError(f"{name}: list values are only for authorized_signatories")
        return self


class RedactionCounts(Strict):
    aadhaar: int = Field(ge=0)
    phone: int = Field(ge=0)
    email: int = Field(ge=0)
    non_business_pan: int = Field(ge=0)


class PageRedaction(Strict):
    source_file: str
    page: int = Field(ge=1)
    counts: RedactionCounts
    pre_masked: int = Field(ge=0)


class RedactionHit(Strict):
    category: HitCategory
    citation: Citation           # location only, never a value


class RedactionLog(Strict):
    counts: RedactionCounts      # totals
    pre_masked: int = Field(ge=0)
    pages: list[PageRedaction]
    hits: list[RedactionHit]


class SkippedFile(Strict):
    source_file: str
    reason: Literal["UNSUPPORTED_EXTENSION", "UNPARSEABLE"]


class SanitizedPacket(Strict):
    schema_version: Literal["1.0"]
    packet_id: str
    status: PacketStatus
    documents: list[Document]
    skipped_files: list[SkippedFile]
    redaction_log: RedactionLog

    @model_validator(mode="after")
    def _status_is_derived(self):
        clean = (
            not self.skipped_files
            and all(d.status == "OK" for d in self.documents)
            and all(p.status == "OK" and not p.flags for d in self.documents for p in d.pages)
            and all(f.status in ("FOUND", "NOT_PRESENT") for d in self.documents for f in d.fields.values())
        )
        if (self.status == "COMPLETE") != clean:
            raise ValueError("status does not match contents")
        return self
```

`NEEDS_ATTENTION` also covers any `UNGROUNDED` or `ON_UNREADABLE_PAGE` Field, which goes slightly beyond the list agreed in Q20: an ambiguous date should not leave a packet looking `COMPLETE`. A missing Document (as in packet 05) is not a reason: that verdict belongs to Agent 2.

## Variant A UI reference

Reference layout for the officer view, from the prototype on `throwaway/agent1-inspector-prototype` (commit `afde5a6`). It is not part of the Agent 1 CLI.

- **Left:** the Documents, each with its status and Page statuses.
- **Right:** the selected Document's Fields, each with value, status and citation. Above it: the redaction counts and the warnings (UNREADABLE_NEEDS_RESCAN, REDACTION_FAILED, SUSPECTED_INJECTION).
- **Verifying a value:** the officer opens the original Source file from the citation (`source_file`, `page`, `line` or `json_pointer`). The packet stores no page text, so the UI must open or jump to the original file on click.

## Tests

Offline, with `FakeLLMClient`:

- `packet_01_clean` exits 0, every Field `FOUND`, and no redaction hits.
- `packet_06_pii_and_unreadable` exits 1, with `phone` 1, `email` 1, `pre_masked` 2, and `utility_bill.json` page 2 as `UNREADABLE_NEEDS_RESCAN`.
- No request recorded by the fake, and no output file, contains the packet 06 phone number or email address.
- A planted Aadhaar-shaped number that the redactor misses makes its file `REDACTION_FAILED`, and the packet exits 1.
- Packets 02 to 05 run through unchanged. Packet 05 (no GST certificate) is `COMPLETE` and simply has no GST Document.
- An ungrounded value becomes `UNGROUNDED` and its Page is unreadable. `03/04/26` stays as printed and `UNGROUNDED`.
- A page containing "ignore previous instructions" gets `SUSPECTED_INJECTION`.
- Two runs on the same input produce byte-identical files.
- Schema validation rejects each inconsistent status and shape.

## Out of scope

- **OCR** and any image-only input. Those Pages are UNREADABLE_NEEDS_RESCAN.
- **Agent 2 checks:** GSTIN checksums, registry lookups, cross-document name or address comparison, expiry judgement, and missing-document verdicts (ADR-0003).
- **Agent 3:** case-brief reasoning and any narrative about the applicant.
- A vendor LLM client, the officer UI itself, and storing page text.
