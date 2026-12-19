# ADR-0019: Live Claude for the Reply Assistant

Status: accepted. Extends ADR-0015 (swappable decision engine).

## Decision
Add a `claude` decision backend that answers only the `reply` task through the Anthropic Messages API (plain `httpx`, no new dependency). It is selected by `FINAI_DECISION_BACKEND=claude`, or automatically when `ANTHROPIC_API_KEY` is set and no backend is named. The model is `FINAI_CLAUDE_MODEL` (default `claude-sonnet-5-5`).

## Why only `reply`
The Investigator and Case Partner produce structured, cited output that the Smart Checker facts must be able to reproduce. They stay on the deterministic sample client even in Live mode. Chat is free text, so it benefits most from a model.

## Safety
- The model sees only facts already prepared for that audience: owners get the checklist and a status line, officers get masked issues and memory. Raw documents and personal data never leave the server.
- The system prompt forbids invented facts, outcome promises and internal terms, and demands a JSON `{text, citations}` reply.
- The existing gates still run on the result: the client-safety filter and no-promise check for owners, the approval-language check for officers, and citations not present in the facts are dropped.
- Any model error, timeout or malformed output falls back to the sample reply and the decider label says so.
- Managers keep the Sample / Live switch and can pause chat. With a key configured, Live is the default until a manager chooses.

## Consequences
Question text typed by users is sent to Anthropic when Live is on; the chat box already blocks personal numbers and emails. Deployments must set `ANTHROPIC_API_KEY` as a secret and never in the client bundle.
