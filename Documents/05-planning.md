# 05 Planning: Team Discussion & Prompting

## Roles (4 teammates; assign names in the first PR)
| Role | Owns |
|---|---|
| Product & Research lead | `01-products.md`, `06-decisions.md` |
| Design & Frontend lead | `02-design.md`, wireframes, UI code |
| Architecture & Agents lead | `03-architecture.md`, Agent 2/3, FastMCP server |
| Engineering & QA lead | `04-engineering.md`, CI, tests, `05-planning.md` |

## Sprint milestones
| Sprint | Goal |
|---|---|
| S1 | Blueprint docs merged; product question (checker vs hand-run review) decided |
| S2 | Agent 2 rules on synthetic packets; server skeleton with read-only tools |
| S3 | TimesFM range check; UI screens 1-2 on sanitized fixtures |
| S4 | Agent 3 brief, screens 3-4, human gate, audit log |
| S5 | Pilot dry run on synthetic packets; fixes |

## Status (PannaDesk)
Backend upgrade, front door, three role workspaces and a Vercel preview are done on `feat/ocr-agents-2-3-api`. Next: live Supabase run, real decision-engine endpoints, officer and owner interviews, PR to `main` after the preview is approved.

## Git workflow
Branch from fresh `main` -> small commits -> push -> PR -> one cross-role review -> squash merge. No direct commits to `main`. Rebase before opening a PR.

## Prompting rules
- **Spec-Driven Development** (write spec/ADR/ticket first, then prompt Claude to implement against it, with tests): anything touching PII, rules, gates, schemas, agents, MCP tools.
- **Vibe coding** (loose iterative prompting): only UI polish: spacing, colours, copy, layout. No vibe-coded logic reaches `main` without a test and review.
- Always give Claude the relevant doc file, name the files it may touch, and ask for tests.

## Checklist
- [ ] Assign names to the four roles
- [ ] Create sprint board (`.scratch/` tickets or GitHub issues)
- [ ] Agree PR template and review rota
- [ ] Settle the product question blocking S1
- [ ] Schedule weekly demo against synthetic packets
