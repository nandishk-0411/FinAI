# PannaDesk Website Blueprint: Master Index

PannaDesk (formerly KYCBOT) is a calm desk where small-business owners and bank officers review paper fairly. The Python package keeps the name `finai`. This folder holds the six documents that specify the website. Implemented UI: `web/` (React 18, Vite, Tailwind; see [02-design.md](02-design.md)). Wireframes: the interactive [pannadesk-blueprint.html](design/wireframes/pannadesk-blueprint.html) (current) and the earlier [kycbot-blueprint.html](design/wireframes/kycbot-blueprint.html) / Excalidraw file (history only).

## The six subclasses

| File | Subclass | What is inside |
|---|---|---|
| [01-products.md](01-products.md) | Products | Market, users (owner, officer, manager), the two journeys, document types, product checklist |
| [02-design.md](02-design.md) | Design | Two zones (3D front door, white workspace), tokens, status pills, per-role screens |
| [03-architecture.md](03-architecture.md) | Architecture | Smart Checker + four AI agents, live FastMCP gates, decision-engine seam, Supabase vault, RBAC |
| [04-engineering.md](04-engineering.md) | Engineering | Stack, env vars, local run, Vercel deployment, `.env` hygiene |
| [05-planning.md](05-planning.md) | Planning | Roles, milestones, status, Git workflow |
| [06-decisions.md](06-decisions.md) | Decisions | ADR index (0001 to 0017) |

Each file ends with a `## Checklist` of `- [ ]` tasks. Tick a task in the same PR that completes it.

## Working as a team without merge conflicts

1. One owner per file (see [05-planning.md](05-planning.md)); others propose changes by PR comment.
2. One branch per task, cut from fresh `main`. Never commit to `main` directly.
3. Append ADRs as new files in `docs/adr/`; never edit an accepted ADR, supersede it.
4. Small PRs, rebase before opening, one cross-role reviewer.

## Status on `feat/ocr-agents-2-3-api`

| Area | State |
|---|---|
| Front door | Built: 8-slide navy 3D page (Lenis, GSAP, lazy Three.js, CSS 3D fallback, reduced motion) |
| Workspaces | Built: sign-in with OTP/2FA prompts, profile and security, owner portal, officer workbench, manager console |
| Backend | Built: applications API, Smart Checker, Reader, Investigator, Case Partner, Reply Assistant, live FastMCP gateway, hash-chained audit, Supabase schema |
| Deployment | Vercel preview from this branch; offline (ephemeral) storage until Supabase keys are set |
| Pending | Live Supabase run, real Jev / Clef / Laya endpoints, TimesFM weights, production SMTP, CSRF and token revocation |
