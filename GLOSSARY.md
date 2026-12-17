# KYCBOT

KYCBOT pre-checks an Indian MSME's onboarding documents for a branch officer. This glossary covers Agent 1 (Intake & PII Guard) and the handoff to Agent 2 (the deterministic rule verifier).

## Language

### Inputs

**Packet**:
One applicant's folder of onboarding material, handed to the branch officer together.
_Avoid_: Application, case, bundle

**Source file**:
A single file inside a Packet.
_Avoid_: Upload, attachment

**Document**:
One logical credential or record (PAN, GST certificate, Udyam certificate, Shop Act licence, Partnership Deed, utility bill). A Source file can hold more than one Document.
_Avoid_: File, certificate (as a generic word)

**Page**:
The smallest unit of a Document that can be judged readable or not.
_Avoid_: Sheet, image

**Business PAN**:
The PAN that identifies the business, not a person: one that appears in two or more Source files of the Packet, or inside a GSTIN. It is never masked.
_Avoid_: Firm PAN (the PAN's own letters do not reliably say what kind of holder it is)

### Protection

**Personal identifier**:
A value that identifies a natural person and is not needed by Agent 2: Aadhaar number, any PAN other than the Business PAN, any phone number, any email address.
_Avoid_: PII (too broad; names and the business's own identifiers are deliberately not in scope)

**Redaction**:
Masking every Personal identifier in a Source file's text, locally, before any text goes to an external AI.
_Avoid_: Anonymization, scrubbing

**Pre-masked placeholder**:
A marker already present in the input where a value was masked before it reached us, such as `[Aadhaar Redacted]`.
_Avoid_: Redacted value

**Redaction log**:
Per-Document, per-Page counts of what Redaction masked, with locations, and never any part of a masked value.
_Avoid_: Audit trail of values

**REDACTION_FAILED**:
The status of a Document withheld from the external AI because Redaction could not be shown to be complete.
_Avoid_: Skipped, errored

### Extraction

**Field**:
One named value Agent 1 reads from a Document (legal name, trade name, PAN, GSTIN, Udyam number, business address, issue date, expiry date, authorized signatory).
_Avoid_: Attribute, property

**Authorized signatory**:
A person named in a Document as able to act for the business, such as a partner in a Partnership Deed.
_Avoid_: Owner, director

**Citation**:
The exact place a Field's value was read from: Source file, Page, and line (or JSON path for JSON sources).
_Avoid_: Reference, source link

**Grounded**:
A Field whose value is found in the redacted text at its Citation, allowing only trivial case and whitespace differences.
_Avoid_: Verified, validated (those belong to Agent 2)

**UNREADABLE_NEEDS_RESCAN**:
The status of a Page whose text cannot be trusted. Fields on it stay empty; they are never guessed.
_Avoid_: Low quality, failed

### Handoff

**Sanitized packet**:
Agent 1's single output for a Packet: its Documents, Fields with Citations, Page statuses and Redaction log. It is Agent 2's only input.
_Avoid_: Output file, cleaned packet

**NEEDS_ATTENTION**:
The status of a Sanitized packet that a human must look at before it is trusted: it has an UNREADABLE_NEEDS_RESCAN Page, a REDACTION_FAILED Document, a suspected injection, or a skipped file. The alternative is COMPLETE.
_Avoid_: Warning, partial

**Agent 1 / Agent 2**:
Agent 1 reads and protects; Agent 2 judges. Agent 1 reports what documents say, Agent 2 decides whether they agree and are valid.
_Avoid_: Extractor / checker as role names

## Verification and brief (Agents 2 and 3)

**Ledger**: Agent 2's `verification_ledger.json`: Findings with rule ids, statuses (PASS, SOFT_FLAG, UNVERIFIED_TIMEOUT, MISSING_OR_UNVERIFIED, HARD_FAIL) and carried-forward Citations. Byte-deterministic; no timestamp.

**HARD_FAIL**: a compliance red line (expired licence, bad PAN or GSTIN format or checksum, GSTIN/PAN mismatch, Cancelled registry status). Neither Agent 3 nor the UI can override it.

**Case brief**: Agent 3's `case_brief.json`: reconciliation findings, a cited officer brief and a client checklist. It never approves an applicant.
