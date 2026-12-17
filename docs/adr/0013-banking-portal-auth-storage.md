# Banking portal redesign, real accounts, and a document-storage seam

Status: accepted. Supersedes ADR-0009 (Glass Iris UI) and the demo-id resolver of ADR-0008.

## Context
The Glass Iris theme (dark orb, hero choreography) did not suit a bank compliance tool, and the `X-Demo-Session` header was not authentication. Uploads lived in memory and a temp directory, so a restart lost every packet.

## Decision
- **UI:** a light, plain banking portal (slate canvas, white cards, navy sidebar, royal-blue primary, text-labelled status pills, tabular figures, reduced-motion safe).
- **Accounts:** SQLite users behind a `UserRepository` protocol (swappable for Supabase Postgres). Passwords use Argon2id (`pwdlib`). Access tokens are 30 minute HS256 JWTs (`pyjwt`) carrying `sub` and `role`; every `/api/officer/*` and `/api/client/*` route checks them server-side, and client routes filter to the caller's own packets. Bank Officer sign-up needs an invite code from `FINAI_OFFICER_INVITE`; `OFFICER-INVITE-DEV` is accepted only when `FINAI_DEMO_MODE=1`.
- **2FA:** optional 6-digit email OTP (`FINAI_EMAIL_OTP=1`; hashed, single-use, 10 minutes, 5 attempts; without SMTP it is logged on the backend console and never returned in JSON) and optional TOTP authenticator (`pyotp`, QR via `segno`), enabled from the Profile. Sign-in runs password, then email OTP, then TOTP through short-lived challenge tokens.
- **Storage:** `DocumentStorage` with `local` (`data/uploads/<owner_user_id>/<packet_id>/<file>`) and `supabase` (private bucket, service-role key kept server-side, downloads proxied by the API). Packets, decisions and the file index (owner and packet ids) are in SQLite.

## Consequences
Packets and decisions survive restarts. The officer UI no longer uploads (clients do). The seeded fixtures carry the owner `SEED-FIXTURE`. Still open, marked `TODO(security-pass)`: rate limiting, CSRF and HTTPS-only cookies, token revocation, TOTP replay protection and secret encryption, encrypted packet JSON, production SMTP and secrets review, and a real run against Supabase (the backend is tested only against a mocked transport).
