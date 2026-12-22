## UI redesign

Read `docs/ui-dev-setup.md` before changing `web/`. Run the site with `python scripts/dev_ui.py` (mock AI, synthetic data, no keys). Work on `ui/<name>/<topic>` branches and open pull requests into `team/ui-baseline`, never `main`. The repository is public: commit no secrets and no real data.

## Agent skills

### Issue tracker

Issues live as local markdown files under `.scratch/<feature>/`. See `docs/agents/issue-tracker.md`.

### Triage labels

Default vocabulary: `needs-triage`, `needs-info`, `ready-for-agent`, `ready-for-human`, `wontfix`. See `docs/agents/triage-labels.md`.

### Domain docs

Single-context: one `GLOSSARY.md` and `docs/adr/` at the repo root. See `docs/agents/domain.md`.
