# KYCBOT final pre-cleanup report (2026-12-21)

Nothing was deleted, deployed, pushed, purchased or changed in production. Production was only read.

## A. Accounts for you to choose from (production, masked)

Keep for sure: manager `ebaf24aa15784907b4065645cf88a86a` (na***@gmail.com), 12 sessions, no applications.

| # | Account ID | Role | Masked email | Organisation | Applications | Sessions | Created (UTC) |
|---|---|---|---|---|---|---|---|
| 1 | `faa4d448531b43e5aa1b88224103e525` | officer (credit_officer) | th***@gmail.com | Synthetic QA Branch | assigned: APP-cf4b0936 | 11 | 12-21 05:38 |
| 2 | `c94c21898a0b4822ba7246d5842bca65` | owner | na***@gmail.com | A Enterprise | owns: APP-cf4b0936 "Synthetic Test Traders" (in_review, 3 documents) | 11 | 12-21 05:43 |
| 3 | `a2d523a24f85466cbdeb10309ee90984` | owner | fa***@ahduni.edu.in | Faith | owns: APP-1e441a66 "Second Synthetic Traders" (draft, 1 document) | 5 | 12-21 07:57 |
| 4 | `65d16e0cee7c40778105b00a94325ac3` | officer (credit_officer) | na***@ahduni.edu.in | Synthetic QA Branch B | none | 4 | 12-21 08:22 |

Accounts 2 and 4 have emails starting `na`, like your manager's, so they may be yours. Reply with the numbers to remove.
Invitations: 4 (2 used by accounts 1 and 4; 2 unused). Stored files: 4 documents under `pannadesk-documents/`.

## B. The ten checks

**1. Test count 270 vs 256.** Not a lost test. My earlier 256 came from the local branch
`feat/kycbot-persistent-workflow`, which is 15 commits behind `origin/main`. `origin/main` collects and passes
**272 tests (0 skipped, 3m18s)**; the branch has 256. No tests were deleted (`git log --diff-filter=D` is empty).
The "270" you were told is within 2 of 272 and was probably an earlier or rounded figure; I could not find it in the repo.

**2. Playwright.** 10/10 passed (47.6s) on the branch, using installed Microsoft Edge (`PW_CHANNEL=msedge`), not
Chromium, against a clean local server with a throwaway database. It was **not** run on `main`'s Google-only build.

**3. Deno.** Installed Deno 2.9.9 via npm into the session scratch folder (nothing global). Edge API test: 12 steps passed.
Parity test against saved Python output: 8/8 passed. Both ran against a throwaway local Postgres with the repo migrations.

**4. Commit.** Committed locally as `04cb4d3` (the edge routes and tests; no push). Not committed: this report, and
`web/src/FrontDoor.tsx`, `web/src/door.css`, `.scratch-vite.log`, which I did not change (something else edited them
since the session started). I deleted one test artefact (`token.out`, a test JWT) and gitignored it.
Still unpushed: `a4d2434` and `04cb4d3`. A dry merge into `origin/main` has no conflicts.

**5. Edge Function on staging: not complete, and blocked.**
- The edge function only has password sign-in (Argon2, TOTP). Production is Google-only. The function has no
  Google sign-in, so it **cannot replace the live API** until Google sign-in, role onboarding, manager allowlist and
  origin allowlist are ported. That is security-critical work I did not do without your go-ahead.
- A real isolated Supabase staging environment (a branch or a second project) is a paid resource: I did not create one.
- Chat, override and MCP routes return 501 until a Python service URL is set.
- Found a bug: the outbound privacy gate flags long digit runs inside `sha256` hashes as phone numbers and withholds them
  (seen in the Deno run). Harmless to safety, but it hides document hashes from responses. Same class as the earlier
  chunk-id fix; not fixed yet.

**6. Persistence.** Verified: production rows created 05:20-08:22 UTC survived seven production deployments between
07:51 and 08:25 UTC, and sessions stayed valid (read-only evidence). Locally: Playwright reload/Back/Forward and expiry
tests, and the Postgres cross-instance and session-restart tests, pass. **Not verified:** two live browsers against
production, and the files in the storage bucket (needs your service key or dashboard; no uploads made to production).

**7. Auth and MFA.** Good: server-side PKCE, Google email must be confirmed, only the manager allowlist can become
manager, officers need a single-use invite, origin allowlist, HttpOnly rotating refresh cookie, CSRF, throttling,
password login returns 403 in Google-only mode. Gaps: the app does not enforce MFA; the manager's MFA is whatever Google
2-Step Verification you turn on (the app's TOTP is for password mode and is off). Turn on Google 2SV (preferably a
passkey/security key) for the manager account, keep the manager allowlist to one or two addresses, and rotate
`FINAI_JWT_SECRET` if it was ever exposed. Supabase notes: leaked-password protection off (low impact),
`vector` extension in `public`, 17 tables with RLS and no policies (intentional; the service key is the only door).

**8. AI and OCR architecture.**

| Part | State |
|---|---|
| Reader / extraction (portal) | Operational, deterministic (rules and regex), text, JSON and text-layer PDFs |
| Privacy shield (redaction, outbound PII gate) | Operational, deterministic |
| Smart checker (GSTIN checksum, expiry, name match, invoice maths), registry, forecast | Operational, deterministic |
| Investigator and Case Partner | **Simulated** ("sample"), even in Live mode: only the `reply` task can reach a model |
| Reply Assistant (chat) | Sample by default; calls Anthropic (`claude-sonnet-5-5`) only when a key is set **and** a manager switches to Live; falls back to sample on error |
| Agent 1 LLM extraction | **Interface only.** `FakeLLMClient` is the only implementation in the repo; no real model is wired |
| OCR (scanned images / image PDFs) | Code exists (Docling/RapidOCR, off by default, `FINAI_OCR=1`), tested only against a stub; not installable on Vercel functions; scans are marked unreadable today |

So switching `ai_mode` to Live would **not** give AI document reading. It only makes chat replies model-written.
Real AI extraction needs a new `LLMClient` implementation plus an OCR worker, then verification on synthetic data.

**9. Provider options, credentials, cost, privacy** (I did not look up current prices; check the provider's page).
- Anthropic (already coded for chat): needs `ANTHROPIC_API_KEY`; optional `FINAI_CLAUDE_MODEL`.
- Other hooks already present: `FINAI_DECISION_BACKEND` = `jev` or `clef` (HTTP endpoints with `FINAI_DECISION_URL` and key), `local` (needs a runtime, not wired).
  Any other provider (OpenAI, Gemini, Azure, Bedrock, a self-hosted model) needs a small new client.
- Cost model: tokens in x price + tokens out x price. A chat reply is roughly 1-2k tokens in and a few hundred out, so
  1,000 replies/month is typically a small amount (single-digit to low-double-digit dollars at current mid-tier model
  prices, to be confirmed). Document extraction costs far more: pages x tokens per page, plus OCR compute (self-hosted
  RapidOCR has no API fee but needs a worker host). Supabase Pro/branching and a worker host are separate costs.
- Privacy: masked facts go to the model; ADR 0001 records that authorized signatory **names go unmasked** to an
  external LLM. Real KYC data is personal data under India's DPDP Act: you need a processing agreement, no-training/
  zero-retention terms, a data-residency decision (Supabase is ap-south-1), a consent and retention policy, and the
  bank's sign-off. Use a local model if names must stay on-premises.

**10. Owner-only task list.**
1. Pick the accounts to remove (section A) and approve the cleanup.
2. Turn on Google 2-Step Verification for the manager account; confirm the manager allowlist.
3. Decide: port Google sign-in into the edge function (and approve a paid staging project), or retire the edge function.
4. Approve pushing `a4d2434`, `04cb4d3` (and a rebase on `main`) as a PR.
5. Decide AI scope and provider; create the API key in your provider console and store it as a Production secret yourself.
6. Decide OCR hosting, or restrict uploads to text and text-layer PDFs.
7. Legal and compliance: DPDP basis, provider agreement, retention, bank approval before real KYC.
8. Confirm `FINAI_ORIGINAL_VIEW` stays off for real clients; keep `FINAI_REQUIRE_PERSISTENCE=1`.
9. Verify bucket files and two-browser persistence in your dashboard with a synthetic upload.
10. Enable leaked-password protection and review the Supabase advisor items.
