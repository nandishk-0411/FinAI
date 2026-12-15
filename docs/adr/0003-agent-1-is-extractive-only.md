# Agent 1 only extracts; Agent 2 is the sole judge

Agent 1 reports what each Document says and where. It does no cross-document comparison, GSTIN checksum, registry lookup, expiry judgement or missing-document verdict. All such checks live in Agent 2, so the deterministic verifier is the single place a KYC pass or mismatch is decided. The cost is that Agent 1's output looks "clean" even for a packet with an expired licence or a bad checksum; only Agent 2 can say so.

## Consequences

Anyone tempted to add a "quick sanity check" to Agent 1 should add it to Agent 2 instead. Duplicated checks would let the two agents disagree.
