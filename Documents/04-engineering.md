# 04 Engineering: Claude Code Implementation

## Stack
- Python 3.11+, Pydantic, `pypdf`
- `fastmcp` (plus FastAPI for the web API)
- `timesfm[torch]==2.0.2` (Apache 2.0; the TimesFM 2.5 model weights; see ADR-0005)
- Frontend: `web/`, React 18 + Vite + TypeScript + Tailwind 3 + Lucide + Recharts, Inter Tight via `@fontsource`
- `pytest`, `ruff`


## Run
```powershell
.venv\Scripts\python.exe -m uvicorn finai.api.app:default_app --factory --port 8000   # API (Docling OCR)
cd web; npm install; npm run dev                                                      # UI on http://127.0.0.1:5173
```
`VITE_API` overrides the API base URL (default `http://127.0.0.1:8000`).
## Check
```powershell
cd web; npm run build                       # tsc + vite
.venv\Scripts\python.exe -m pytest -v
npx impeccable detect http://127.0.0.1:5173
```
## Layout
`web/src`: `api.ts` (types, fetch), `anim.ts` (entrance timeline, online hook), `ui.tsx` (GlassOrb, verdict pill, drawer), `Shell.tsx`, `Login.tsx`, `Client.tsx`, `Officer.tsx`, `index.css` (tokens, `--u` scale).
## Known gaps
No front-end unit tests yet; the bundle is one ~590 kB chunk (Recharts); sign-in is demo-only.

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
- [x] Frontend scaffold (`web/`) consuming live API
- [ ] `fastmcp`, `timesfm[torch]==2.0.2` extras; `finai.server`
- [ ] Front-end tests; code-split Recharts (single ~590 kB chunk)
- [ ] CI step for `npm run build`
