# Redaction failure withholds only that Document, never the whole packet

Before each LLM call the redacted text is re-scanned for leftover personal identifiers. If one is found, or a detector crashes, that Document is never sent, is marked REDACTION_FAILED, and the Sanitized packet becomes NEEDS_ATTENTION. The other Documents still go through. We chose this over aborting the whole packet (one bad scan would block the officer entirely) and over sending anyway (a privacy leak is our worst failure). The cost is that Agent 2 must treat NEEDS_ATTENTION as "not clean", never as "no mismatch found".

## Consequences

Agent 2 must read the packet status before it judges anything.
