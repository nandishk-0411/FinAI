## UI redesign

Read `docs/ui-dev-setup.md` before changing `web/`. Run the site with `python scripts/dev_ui.py` (mock AI, synthetic data, no keys). Work on `ui/<name>/<topic>` branches and open pull requests into `team/ui-baseline`, never `main`. The repository is public: commit no secrets and no real data.

## Agent skills

### Issue tracker

Issues live as local markdown files under `.scratch/<feature>/`. See `docs/agents/issue-tracker.md`.

### Triage labels

Default vocabulary: `needs-triage`, `needs-info`, `ready-for-agent`, `ready-for-human`, `wontfix`. See `docs/agents/triage-labels.md`.

### Domain docs

Single-context: one `GLOSSARY.md` and `docs/adr/` at the repo root. See `docs/agents/domain.md`.

## Expo development instructions

For the Expo project, read Documents/EXPO_MASTER_PLAN.md, Documents/EXPO_PROGRESS.md and Documents/EXPO_ACCEPTANCE_TESTS.md in full. Treat them as the working requirements and review pending owner decisions. Update progress after validated milestones. Do not mark proposals as implemented.

Preserve the rehearsed presentation environment. Use the separately designated functional worktree and isolated test resources. Never rebuild the presentation frontend, reset its data or stop unrelated workers. Keep the public repository free of secrets and actual personal/business document data; report security incident details privately.

Finish the baseline status report before architecture changes. Follow acceptance gates and verify real worker/model modes. Do not bypass tests, role checks or privacy controls. Ask the project owner before major scope changes, spending, destructive actions, migrations to production, merging main or promoting the live release. Keep the UI team's branch and API contract rules above intact.

If bringing these docs into another worktree, import only the planning files and reconcile existing CLAUDE.md instructions; do not merge this document branch wholesale.

UI/UX ownership: the teammates, using their own Claude sessions, own design and frontend implementation (including animation and 3D effects). The functional session owns APIs, agents, security and release integration/testing, not an independent visual redesign. Teammates submit reviewed UI pull requests to team/ui-baseline; coordinate API needs and integrate a reviewed UI revision into the functional candidate only after baseline verification and owner approval.
