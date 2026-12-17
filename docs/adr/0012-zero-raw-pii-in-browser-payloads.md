# Zero raw PII in browser payloads; inspect originals via citations

## Status
Accepted

## Context
The UI runs in the browser; anything in its payloads can leak via logs, caches, extensions or screenshots.

## Decision
API responses carry only the sanitized packet, findings and citations. Raw Aadhaar, personal PAN, phone and email never leave the redaction boundary. To check a value, the officer opens the original through a citation (file, page, line or JSON pointer) in a controlled local viewer.

## Consequences
Officers need access to original files separately; the viewer design is an open task. Output gate re-scans every response for PII patterns.
