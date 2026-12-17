# 05 Planning: Team Discussion & Prompting

## Roles (4 teammates: Nandish Khandelwal, Ayush Salecha, Dhruvi Mehta, Faith Stephen; map names to roles in the first PR)
| Role | Owns |
|---|---|
| Product & Research lead | `01-products.md`, `06-decisions.md` |
| Design & Frontend lead | `02-design.md`, wireframes, UI code |
| Architecture & Agents lead | `03-architecture.md`, Agent 2/3, FastMCP server |
| Engineering & QA lead | `04-engineering.md`, CI, tests, `05-planning.md` |

## Sprint milestones
| Sprint | Goal | State |
|---|---|---|
| S1 | Blueprint docs merged; product question decided | Done (`decision.md`, 15 Dec 2026) |
| S2 | Agent 2 rules on synthetic packets; server skeleton with read-only tools | Done |
| S3 | TimesFM range check; UI screens 1-2 on sanitized fixtures | UI done; TimesFM weights never run, baseline in use |
| S4 | Agent 3 brief, screens 3-4, human gate, audit log | Brief, screens and gate done; audit log is in memory only |
| S5 | Demo and security pass: `security-checklist.md`, demo script and slides | In progress |

## Git workflow
Branch from fresh `main` (or from the feature branch you are documenting, as `docs/compliance-and-demo` did from `feat/ocr-agents-2-3-api`) -> small commits -> push -> PR -> one cross-role review -> squash merge. No direct commits to `main`. Rebase before opening a PR.

## Prompting rules
- **Spec-Driven Development** (write spec/ADR/ticket first, then prompt Claude to implement against it, with tests): anything touching PII, rules, gates, schemas, agents, MCP tools.
- **Vibe coding** (loose iterative prompting): only UI polish: spacing, colours, copy, layout. No vibe-coded logic reaches `main` without a test and review.
- Always give Claude the relevant doc file, name the files it may touch, and ask for tests.

## Checklist
- [ ] Assign names to the four roles
- [ ] Create sprint board (`.scratch/` tickets or GitHub issues)
- [ ] Agree PR template and review rota
- [x] Settle the product question blocking S1 (`decision.md`)
- [ ] Schedule weekly demo against synthetic packets (script: `07-demo-script.md`)
