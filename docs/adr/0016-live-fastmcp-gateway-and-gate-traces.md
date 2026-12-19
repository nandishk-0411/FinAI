# Agents reach data only through a live FastMCP gateway; Gate 1 and Gate 2 are traced

## Status
Accepted. Extends ADR-0011.

## Context
ADR-0011 required read-only tools and code-enforced gates. Agents were still calling Python helpers directly.

## Decision
- Agents 2 to 4 call tools through `fastmcp.Client` (`mcp_client.py`, `McpGateway`). Tools: `get_application_context`, `search_case_memory`, `get_smart_check_results`, `get_investigator_report`, plus the request-only `request_officer_decision`.
- **Gate 1** (input): valid ids and enums, a 10 to 1000 character reason, no `APPROVE` on a `HARD_FAIL`. **Gate 2** (output): withholds personal data and numbers not present in the sources.
- Every call, allowed or blocked, is written to `mcp_traces` (caller, tool, masked inputs, both gate results, status, duration). Officers see it as the Safety checkpoint log and can fire two harmless "Try a Blocked Action" calls.

## Consequences
Blocked behaviour is demonstrable on screen and auditable. Traces store masked inputs only. MCP transport is in-process; network authentication is still future work.
