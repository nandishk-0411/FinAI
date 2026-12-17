# KYCBOT Website Blueprint: Master Index

KYCBOT is the MSME Branch Onboarding Copilot. This folder holds the six documents that together specify the website. Implemented UI: `web/` (React, Glass Iris; see [02-design.md](02-design.md)). Wireframe: [kycbot-blueprint.excalidraw](design/wireframes/kycbot-blueprint.excalidraw) (Excalidraw, 5 screens) and a screenshot-ready [blueprint canvas](design/wireframes/kycbot-blueprint.html).

## The six subclasses

| File | Subclass | What must be done inside it |
|---|---|---|
| [01-products.md](01-products.md) | Products | Market, category, primary user, document types, Session 6 anomaly use case. Product task checklist. |
| [02-design.md](02-design.md) | Design | UX rules, Document Inspector layout, badge colours, zero-PII display, citation behaviour. Design checklist. |
| [03-architecture.md](03-architecture.md) | Architecture | UI -> server -> Agent 1 -> Agent 2 -> Agent 3, MCP tools, gates, injection defence. Architecture checklist. |
| [04-engineering.md](04-engineering.md) | Engineering | Stack, `.venv`, Claude Code permissions, `.env` hygiene. Engineering checklist. |
| [05-planning.md](05-planning.md) | Planning | Roles, milestones, Git/PR workflow, prompting rules. Planning checklist. |
| [06-decisions.md](06-decisions.md) | Decisions | ADR summaries (0001-0004), full ADR-0005 to 0007, how to add more. |

Each file ends with a `## Checklist` of `- [ ]` tasks. Tick a task in the same PR that completes it.

## Working as 4 teammates without merge conflicts

1. **One owner per file.** Only the owner edits that file directly (owners are listed in [05-planning.md](05-planning.md)). Others propose changes by PR comment or a small PR to the owner's branch.
2. **One branch per task**, named `docs/<subclass>-<topic>` or `feat/<topic>`, cut from fresh `main`. Never commit to `main`.
3. **Edit only your own checklist items** and append new ADRs as new files in `docs/adr/` (never edit someone else's ADR number; take the next free one and announce it in chat).
4. **Small PRs, rebase before opening** (`git fetch && git rebase origin/main`). One reviewer from another role approves.
5. The wireframe file is owned by the Design owner. Change it by PR only.

## Status on `feat/ocr-agents-2-3-api`

| Area | State |
|---|---|
| Docs 01-06, wireframes | Carried over from `docs/website-blueprint-and-wireframes`; 02, 03, 04, 06 merged with the implementation notes |
| `web/` portal | Built: Login Gate, Client Portal, Officer Portal (5 blueprint screens) |
| FastAPI bridge | `src/finai/api/`; Agents 1-3 run on upload |
| Added since | Seeded fixtures, outbound PII gate, redacted citation endpoint, forecast seam (baseline), FastMCP server |
| Pending | TimesFM weights, forecast in the ledger, persistent audit store, real auth/RBAC, encrypted storage, upload hardening (all `TODO(security-pass)`) |

`design/DESIGN_SYSTEM.md` is the blueprint's light palette; the shipped theme is Glass Iris (see 02-design.md and `docs/adr/0009`).
