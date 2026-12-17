# Read-only FastMCP tools, code-enforced gates, human-only final approval

## Status
Accepted

## Context
LLM agents can be steered by hostile document text. A bank cannot let a model approve or reject a customer.

## Decision
Every MCP tool exposed to a model is read-only. Input and output gates (schema validation, redaction re-scan, citation checks) are enforced in code, not in prompts. `approve_case`, `reject_case` and `request_rescan` exist only behind the officer-authenticated UI, require a reason, and are audit-logged (maker-checker).

## Consequences
Agents cannot cause side effects; every state change has a named human. More plumbing: a separate human-action API and audit log.
