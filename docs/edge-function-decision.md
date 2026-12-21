# Do we need Supabase Edge Functions? (decision memo, 2026-12-21)

**Recommendation: no. Keep FastAPI on Vercel as the production API. Do not replace it.** The Edge Function branch
(`feat/kycbot-persistent-workflow`, commits `a4d2434`, `04cb4d3`) stays preserved and undeployed.

## What works today
FastAPI on Vercel passes 274 tests and 12 browser tests, serves Google-only sign-in, writes to Supabase Postgres and
Storage, and survives redeploys (data verified; see report). Nothing is broken that the edge function would fix.

## What the edge function would buy
- Colocation with the database and one vendor for data plus API.
- No Python cold start or bundle limits for the core routes.
That is a modest gain, not a need.

## What it costs
- A second implementation of every rule (readers, shield, checker, gates, auth) in Deno, kept in parity forever.
  Parity is already a standing risk (the SHA-256 gate bug existed in both copies).
- It cannot host OCR or any local model (CPU, memory and package limits), so the Python service stays anyway for the
  AI work. We would run two backends instead of one.
- It has no Google sign-in today. Its auth is password plus TOTP, which production has switched off.

## If you still want it: parity checklist (all required before any cutover)
1. Google sign-in: PKCE start/callback against Supabase Auth, confirmed-email checks, `google_identities` linking,
   manager allowlist, officer invite consumption in one transaction, allowlisted origins, password routes disabled.
2. Every FastAPI route present with the same authorization (officer assignment, original-viewer rules, owner isolation).
3. Same gates (including the SHA-256 digest fix), same audit chain format, same session table semantics.
4. The Python test suite run against the Deno API, plus the Playwright suite, plus parity fixtures.
5. Staging on a separate Supabase project or branch (paid), then a rewrite in `vercel.json` only after sign-off.
Estimated effort: 1 to 2 weeks; no user-facing benefit. Not recommended until a concrete limit is hit (for example
Vercel timeouts on large uploads).
