# Release smoke test and rollback (staged build from `main`)

Staged deployment: from `main` @ `9be6834` (PRs #63, #64, #65 merged). Production target, **not promoted**.
Rollback target (currently live): `dpl_8NFQ9VsShw37Jcswxk6r2uBJbmfb`, `main` @ `3058cea` (PR #62).

## Rollback
Vercel dashboard > finai > Deployments > `dpl_8NFQ9VsShw37Jcswxk6r2uBJbmfb` > Promote to Production, or
`vercel rollback dpl_8NFQ9VsShw37Jcswxk6r2uBJbmfb`. Database changes in this release: none (no migrations).

## Before promoting (staged URL, owner)
Google OAuth only allows the canonical site URL and the origins in `FINAI_GOOGLE_ALLOWED_ORIGINS`, so a real
Google sign-in on a staged `*.vercel.app` URL is refused by design. Everything below that does not need Google is
checked on the staged URL; the Google steps run on the canonical domain right after promotion.

## After promotion, canonical domain (owner does the Google logins)
Use only synthetic documents. Keep the old deployment ready to roll back.
1. `GET /api/health`: `database.kind=supabase`, `connected=true`, `storage.kind=supabase`, `sessions.survive_restart=true`.
2. Front door at 390px, 768px and 1280px: Business Owner, Officer and Manager buttons are in the top bar, stay
   visible while scrolling, and each opens its sign-in page.
3. Manager: Google sign-in as an allow-listed manager; the console loads; generate an officer invite.
4. Officer: sign in with Google using the invite; the invite cannot be reused.
5. Owner: sign in with Google, create an application, upload a synthetic file, see progress.
6. Officer assignment: as the officer, open the case (not assigned): "Open original" is refused (403). Manager
   assigns the case to that officer: the original opens. Another officer still cannot open it.
7. Privacy gate: upload a synthetic JSON with a `sha256` field; the officer view shows the document hash and
   no raw phone or Aadhaar numbers.
8. Rate limits: reload the front door about 40 times quickly from one browser; sign-in still works (probe budget is
   separate), and 31 failed sign-in attempts in a minute return 429.
9. Persistence: note the time, ask for a redeploy of the same build, then reload the signed-in tab. You stay
   signed in; the case and files are still there.
10. Password login is refused (`POST /api/auth/login` returns 403 in Google-only mode).
Stop and roll back if any step fails.
