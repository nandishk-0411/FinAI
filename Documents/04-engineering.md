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
## Seed, MCP, forecast
```powershell
.venv\Scripts\python.exe -m uvicorn finai.api.app:default_app --factory --port 8000   # seeds 6 fixtures (FINAI_SEED_SYNTHETIC=0 to skip)
.venv\Scripts\python.exe -m pip install -e ".[mcp]"                                      # fastmcp
.venv\Scripts\python.exe -m finai.mcp_server                                            # stdio MCP server
```
Connect it to Claude Code yourself (nothing here edits your config):
```powershell
claude mcp add kycbot --scope project -- .venv\Scripts\python.exe -m finai.mcp_server
```
Suggested `.claude/settings.json` permissions: allow `mcp__kycbot__list_packets`, `get_packet_summary`, `verify_gstin_checksum`, `lookup_mock_registry`, `get_forecast_summary`; keep `mcp__kycbot__request_officer_decision` under `ask`.

TimesFM: `pip install -e ".[forecast]"` (`timesfm[torch]==2.0.2`, ADR-0010) and set `FINAI_TIMESFM=1` to download the ~1.6 GB weights. Without both, the labelled baseline runs. The adapter has not been run here.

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
- [x] `mcp` and `forecast` extras; `finai.mcp_server`
- [ ] Front-end tests; code-split Recharts (single ~590 kB chunk)
- [ ] CI step for `npm run build`
