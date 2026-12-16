# 04 Engineering: Claude Code Implementation

## Stack
- Python 3.11+, Pydantic, `pypdf`
- `fastmcp` (plus FastAPI for the web API)
- `timesfm[torch]==2.0.2` (Apache 2.0; the TimesFM 2.5 model weights; see ADR-0005)
- Frontend: HTML/JS, React if the UI outgrows plain pages
- `pytest`, `ruff`

## Setup
```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -e ".[dev]"
ruff check . ; ruff format --check . ; pytest
```
Pin new dependencies in `pyproject.toml`; never install globally.

## `.claude/settings.json` permissions (project-shared)
```json
{
  "permissions": {
    "allow": ["Read", "Glob", "Grep", "Bash(pytest:*)", "Bash(ruff:*)", "Bash(git status:*)", "Bash(git diff:*)", "Bash(git log:*)"],
    "ask": ["Edit", "Write", "Bash(git commit:*)", "Bash(git push:*)", "Bash(pip install:*)"],
    "deny": ["Read(./.env)", "Read(./.env.*)"]
  }
}
```
Personal overrides go in `.claude/settings.local.json` (git-ignored).

## `.env` hygiene
- `.env` is git-ignored; commit only `.env.example` with empty values.
- Never print, log or paste key values; never send them in prompts.
- Registry/LLM API keys are test-mode keys until a bank agreement exists.
- Check before every commit: `git check-ignore -v .env`.

## Checklist
- [ ] Add `fastmcp`, `fastapi`, `timesfm[torch]==2.0.2` to optional extras in `pyproject.toml`
- [ ] Commit `.claude/settings.json` per above and `.env.example`
- [ ] Skeleton for `finai.agent2` and `finai.server` with tests
- [ ] Verify TimesFM loads on a team laptop (CPU) and record load time
- [ ] CI runs ruff + pytest on every PR
- [ ] Frontend scaffold that consumes the sanitized packet fixture
