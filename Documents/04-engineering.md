# 04 · Engineering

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
