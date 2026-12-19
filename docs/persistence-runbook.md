# Persistence runbook (Supabase)

Why accounts vanished: a Vercel preview with no `SUPABASE_DB_URL` falls back to SQLite in `/tmp`,
which is per instance and erased on cold start. `FINAI_REQUIRE_PERSISTENCE=1` makes the app refuse
to start in that state instead of silently losing data.

Owner-only steps (secrets are never read, printed or committed by the agent):

1. Apply `supabase/migrations/0002_sessions_and_progress.sql` (additive, idempotent) in the
   Supabase SQL editor or with `supabase db push`. 0001 is already applied.
2. In Vercel, scoped to the exact preview branch, set `SUPABASE_DB_URL` (Connect, transaction
   pooler, TLS) and `SUPABASE_SERVICE_ROLE_KEY`. Keep `FINAI_JWT_SECRET` stable.
3. Override `STORAGE_BACKEND=supabase`, and set `FINAI_REQUIRE_PERSISTENCE=1`,
   `FINAI_ORIGINAL_VIEW=1` for the synthetic demo. Keep `FINAI_SEED_DEMO_CASES=0` and
   `FINAI_SEED_SYNTHETIC=0`.
4. Redeploy. `/api/health` must show `database.kind=supabase`, `connected=true`,
   `storage.kind=supabase`. HTTP 200 alone proves nothing.
5. Upload a synthetic file, then confirm the row in `documents` and the object in the private
   bucket (Storage API / dashboard, never SQL against `storage.objects`), from a second browser,
   and again after a redeploy.

Tests: `pytest tests/test_postgres.py` runs the workflow and cross-instance concurrency against a
real local Postgres (`pgserver`). Browser flow: `cd web && npx playwright test`.
