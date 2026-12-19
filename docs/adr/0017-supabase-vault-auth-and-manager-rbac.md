# Supabase Postgres and private Storage vault; Argon2/JWT/OTP/2FA; manager RBAC

## Status
Accepted. Supersedes the persistence parts of ADR-0013.

## Context
Owners upload real-looking papers; officers need controlled access; a branch manager must govern who gets in.

## Decision
- One schema (`supabase/migrations/0001_pannadesk_schema.sql`, mirrored in `db.py`) runs on **Supabase Postgres** (`PgDatabase`) or **SQLite** when `SUPABASE_URL` is unset. RLS is enabled with no policies; only the server's service-role connection reads data.
- Documents live in the private bucket `pannadesk-documents`: direct upload up to 4 MB, signed upload up to 10 MB, extension, MIME and magic-byte checks.
- Accounts: Argon2id passwords, short-lived JWTs, optional 6-digit email OTP, optional authenticator (TOTP) 2FA, auth throttling.
- Roles: `owner`, `officer`, `manager`. Officers have levels (`junior_reviewer`, `credit_officer`, `auditor`). Officer sign-up needs a manager-issued expiring **Login Code**. Managers also suspend or reactivate staff, assign files, see storage use, switch AI mode, pause AI chat and read a hash-chained oversight log.
- Service-role keys and the database URL are server environment variables only and are never shipped to the browser.

## Consequences
Offline mode keeps tests and demos working. Serverless disk is ephemeral, so a deployment without Supabase loses data on cold start. Live Postgres and Storage paths still need a run against a real project.
