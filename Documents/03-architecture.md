# 03 · Architecture

```
web/ (React, Vite :5173)  --fetch + X-Demo-Session-->  FastAPI (src/finai/api, :8000)
                                                        └─ run_pipeline: Agent 1 → Agent 2 → Agent 3
```
- `web/src/api.ts` is the only network layer. `useOnline` pings `/openapi.json` every 5s and the shell shows an offline banner.
- Endpoints used: `POST /api/auth/dev-login`, `POST /api/packets/upload`, `GET /api/client/packets/{id}`, `GET /api/officer/packets`, `GET /api/officer/packets/{id}`, `POST /api/officer/packets/{id}/decision`.
- Client portal consumes the closed `ClientView`; the officer portal consumes `officer_view` (documents with citations, PII counts, ledger, case brief, decisions).
- The client has no "list my packets" endpoint, so its last packet id and update history live in `localStorage` per demo id.
- Monthly sales range (TimesFM 2.5): the chart slot is wired but empty; no backend field carries the series yet.
- CORS allows only `127.0.0.1`/`localhost` on 5173 and 4173 (ADR-0008 caveats apply).
