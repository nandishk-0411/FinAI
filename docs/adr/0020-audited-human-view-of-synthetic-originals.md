# 0020. Audited human view of synthetic originals

Status: accepted for the synthetic-only college demo. Not approved for real documents.

## Context

ADR-0012 forbids raw PII in normal browser payloads. An officer still cannot review a case
properly without opening the owner's actual file, and citations ("line 3 of the deed") need a
real file to point at. This project only ever holds invented documents.

## Decision

A separate endpoint, `GET /api/officer/applications/{app}/documents/{doc}/content`, streams the
stored original to a signed-in officer, and only when `FINAI_ORIGINAL_VIEW=1` (default off).

- Authorised on every request: officer role, active account, assignment (`can_see`), and the
  document must belong to that application. Guessed ids and other cases return 404. Owners and
  managers get 403.
- Audited as `document.view` with ids, byte count and staff level. Never content, tokens or URLs.
- Bytes are checked against the stored SHA-256 before they are sent.
- Served `no-store`, `nosniff`, with a sandboxing CSP. Only PDF and images are inline; text and JSON
  are sent as `text/plain` and rendered escaped by the client. Object URLs are revoked.
- Not reachable from agents, MCP tools, RAG or any prompt. Agents still read only the
  Privacy-Shield-masked Reader output.
- The client identity strip (`/client`) returns only what the owner typed into their account
  (full name, organisation) and the business name. No contact fields, hashes, tokens, OTP/TOTP or
  document-extracted identifiers, and none of it is put in agent context.

## Not decided here

Real PII-bearing files need a redacted view or a separate approved secure-review design before the
flag may be enabled. The PII/output gate is unchanged and still wraps every JSON payload.
