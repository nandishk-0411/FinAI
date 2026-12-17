# Agent 3's claims pass a Python citation gate, and it cannot change a verdict

Agent 3 drafts text through a pluggable client. Plain Python then keeps a claim only if every citation is a real finding id (`F-xxx`, from the ledger or Agent 3's own reconciliation) or a real `{source_file, page, line | json_pointer}` found in the Sanitized packet. Uncited, wrongly cited or approval-worded claims are dropped and listed in `flagged_claims`. Client-facing text must also pass a leak scan (rule ids, formulas, fraud talk, identifiers); a failing item is replaced with fixed wording. The brief's `overall` is the worse of the ledger and reconciliation, `hard_fail_ids` are copied verbatim, and `applicant_approved` is the literal `False`.

## Considered Options

- **Trust the model to cite**: rejected, same reasoning as ADR-0002.
