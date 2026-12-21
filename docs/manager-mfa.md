# Manager MFA and authentication controls

Production runs Google-only sign-in (`FINAI_GOOGLE_ONLY=1`). The app issues its own short-lived access token and a
rotating HttpOnly refresh cookie after Google proves identity. Google proves **who**, the app decides **what**.

## Requirements for the manager account

The app does not run its own second factor in Google-only mode (its TOTP code path belongs to password mode, which
returns 403 here). Manager MFA is therefore Google's, and it is the owner's job to enforce it:

1. Turn on Google 2-Step Verification for every address in `FINAI_GOOGLE_MANAGER_EMAILS`. Prefer a passkey or
   hardware security key over SMS. Save backup codes offline.
2. Keep that list to one or two named people. Manager is the only role that can issue officer invites, assign cases,
   change system settings and read the audit log.
3. If the manager account sits in Google Workspace, require 2SV for the organisational unit (Admin console >
   Security > 2-Step Verification, "Enforcement: On") so it cannot be switched off.
4. Rotate `FINAI_JWT_SECRET` (Production only) after any suspected exposure. It signs all sessions, so rotating it
   signs everyone out.
5. Review `audit_log` periodically; the hash chain verifies from the Manager console.

## Controls already in the code (verified by tests)

Server-side PKCE; Google email must be confirmed; manager only if the email is on the allowlist; officers need a
single-use, expiring, revocable invite; sign-in only from an allowlisted https origin; rotating refresh tokens with
reuse detection; CSRF on cookie routes; per-IP and per-account throttling; password login disabled; dead or revoked
tokens are always 401.

## Known gaps

- No app-enforced step-up for sensitive manager actions (invites, assignments, AI mode). Optional hardening:
  require a fresh Google re-authentication (<10 minutes) for those routes.
- Supabase "leaked password protection" is off; low impact because passwords are unused.
- The service-role key and database URL bypass RLS (no policies by design). Treat them as production secrets:
  Production scope only, never in Preview.
