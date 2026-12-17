# Demo auth and in-memory storage are a seam awaiting the security pass

`AuthProvider` resolves synthetic demo ids (`CLIENT-DEMO-01`, `OFFICER-DEMO-01`) to a role and session label from an `X-Demo-Session` header. It is NOT authentication: no passwords, no real identities, no tokens. `PacketStore` and `DecisionStore` are in-memory; decisions are append-only but not encrypted or tamper-evident. Uploads need a `demo_ack` flag, and text uploads that look like real data (a non-`SYNT` PAN or GSTIN, an Aadhaar-shaped number) are refused with a demo banner. The client and officer payloads are built separately (`api/views.py`); the client model is closed. A HARD_FAIL packet cannot be approved through the API.

## Consequences

Every seam is marked `TODO(security-pass)`. Do not expose this API beyond localhost. Image and PDF uploads cannot be scanned before OCR, so the demo acknowledgement is their only guard.
