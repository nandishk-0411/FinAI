# 04 Engineering: Claude Code Implementation

## PannaDesk quick start
```powershell
$env:FINAI_SEED_DEMO="1"; $env:FINAI_SEED_PASSWORD="<choose one>"; $env:FINAI_JWT_SECRET="<48+ random chars>"
.venv\Scripts\python.exe -m uvicorn finai.api.app:default_app --factory --port 8000
cd web; npm install; npm run dev        # http://127.0.0.1:5173 (proxy /api to :8000)
```
Seeded accounts (only when `FINAI_SEED_DEMO=1`): `manager@pannadesk.test`, `officer@pannadesk.test`, `owner@pannadesk.test`, all sharing `FINAI_SEED_PASSWORD` (a random one is printed to stderr if unset). The password is never in the client bundle.

## Environment variables (server only)
| Variable | Purpose |
|---|---|
| `FINAI_JWT_SECRET` | Signs sessions (required in production) |
| `FINAI_SEED_DEMO`, `FINAI_SEED_PASSWORD` | Demo accounts and sample applications |
| `FINAI_DEMO_MODE` | Demo banner and dev officer invite |
| `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY`, `SUPABASE_DB_URL`, `SUPABASE_STORAGE_BUCKET` | Real Postgres + private vault; unset = offline SQLite and local files |
| `STORAGE_BACKEND` | `local` or `supabase` (auto when URL + key are set) |
| `FINAI_DECISION_BACKEND` / `_URL` / `_KEY` | `sample` (default), `jev`, `clef`, `local` |
| `FINAI_DB_PATH`, `FINAI_UPLOADS_DIR` | Offline paths (`/tmp` on Vercel) |

Never commit `.env`; the service-role key must never reach the browser.

## Deploying to Vercel
`vercel.json` builds `web/` (`npm ci && npm run build`, output `web/dist`), bundles `api/index.py` with `src/` and the synthetic data, rewrites `/api/*` to FastAPI and everything else to `index.html`. Python deps come from `pyproject.toml`. Set the variables above in the project (mark secrets Sensitive). Without Supabase variables the function uses `/tmp`, so uploads and accounts reset on cold start. Check `/api/health`: it reports the database and storage kind.

## Stack
- Python 3.11+, Pydantic, `pypdf`
- `fastmcp` (plus FastAPI for the web API)
- `timesfm[torch]==2.0.2` (Apache 2.0; the TimesFM 2.5 model weights; see ADR-0005)
- Frontend: `web/`, React 18 + Vite + TypeScript + Tailwind 3 + Lucide + Recharts, `motion`, `gsap`, `lenis`, `three` + `@react-three/fiber` v8 + `drei` v9, Plus Jakarta Sans and Inter via `@fontsource`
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
## Auth, database and storage
- Config: `.env` at the repo root (copy `.env.example`; `.env` and `data/uploads/` are git-ignored). `finai/config.py` reads it without overriding real env vars.
- Dev run: set `FINAI_DEMO_MODE=1`, start `uvicorn finai.api.app:default_app --factory --port 8000`, then `npm run dev` in `web/` (proxy target `FINAI_API`, default `http://127.0.0.1:8000`). Officer sign-up needs `FINAI_OFFICER_INVITE`; in demo mode only, the default is the clearly marked `OFFICER-INVITE-DEV`.
- SQLite file `data/finai.db` (`FINAI_DB_PATH`). Moving to Supabase Postgres means writing Postgres versions of `SqliteUserRepository`, `SqlitePacketStore`, `SqliteDecisionStore` and `DocumentIndex`; routes do not change.
- `STORAGE_BACKEND=local|supabase`. Supabase needs `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY`, `SUPABASE_STORAGE_BUCKET` and a bucket created as **private**. Tests mock it with `httpx.MockTransport`.
- Upload notes: filenames are sanitised, not rejected; scanned PDFs and images need `pip install 'finai[ocr]'` (otherwise a clear 422 says so); client download is a server proxy after an owner check.
- Open items (`TODO(security-pass)`): rate limits, HTTPS-only cookies and CSRF (tokens are Bearer headers today), token revocation after password change, TOTP replay protection and secret encryption, encrypted `result_json`, production SMTP and secret-manager review.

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
