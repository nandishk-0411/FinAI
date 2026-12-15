# Authorized signatory names go to the external LLM unmasked

Redaction masks Aadhaar numbers, non-business PANs, phones and emails, but not names. Authorized signatory names are personal data under the DPDP Act and will be sent to the external LLM so Agent 1 can extract them. We accept this because Agent 2 must match signatory names across Documents, and pseudonymizing them would break that match. Names alone, without an identifier beside them, are the lowest-sensitivity data in a Packet.

## Considered Options

- **Pseudonymize names (token per person)**: rejected, since Agent 2 loses exact-name matching and typo detection.
- **Extract signatories locally without the LLM**: rejected for v1, since signatory layouts vary too much for rules.

## Consequences

Revisit if a bank requires names to stay on its own machine. The fix then is a local model for the signatory Field, not a change to Redaction.
