# Next staged release plan (PR #66 + PR #67, release candidate `release/combined-66-67`)

Contents:
- PR #66: shared rate limiting, per-user budgets, view-only auditors cannot run analysis or chat, first-release
  packet routes off in Google-only mode.
- PR #67: the document viewer no longer re-requests a file after a refusal and shows a clear access-denied message.

The two ship together and are never deployed or promoted separately. The merge of both is conflict-free.
Release-candidate checks (local): backend 298 passed, ruff clean, TypeScript and build pass, Playwright 14/14.

## Before merge
1. CI green on the PR (backend, web build, Playwright). Do not merge until the owner approves.
2. Owner decision: apply migration `20261221120000_rate_limits.sql` to production now or after the deploy.

## Staged deployment
1. Merge to `main` (production auto-assignment stays off, so Vercel builds it as a staged production
   deployment; verify first that the new deployment has no production domain alias).
2. Apply the migration (SQL editor or `supabase db push`); confirm with
   `select count(*) from public.rate_limits;` and that `anon` has no privilege:
   `select has_table_privilege('anon','public.rate_limits','select');` returns false.
3. Validate the staged URL (SSO-protected, use the Vercel share link): `/api/health`, `/api/auth/config`
   (`google_only: true`), front door nav at 390, 768 and 1280 px.
4. Authenticated checks on the staged URL are limited because Google sign-in is allowed only on the canonical
   origin. Run the full authenticated list in `docs/release-smoke-test.md` right after promotion.

## Regression checks after promotion
Rate limits are shared: from one machine, 70 quick sign-in attempts must return 429 with `Retry-After`
(run once, from a test machine, not a burst against production); refresh probes do not block sign-in.
Officer assignment, hash display, upload, logout and re-sign-in as in the smoke test. Watch runtime logs for
"shared rate limit unavailable" (fallback mode).

## Rollback
Promote the previous deployment (currently `dpl_EXR1jefkWVioDhUD65KSbbeom9bj`, commit `959b819`, which has the
same tree as `main` at `9be6834`). The migration is additive and can stay: the old code ignores the table.
To remove it later: `drop table public.rate_limits;`.

## Monitoring after the release (denial loop)
Legitimate denials stay in the audit log; nothing is deleted. Baseline before release: 587 `document.view_denied`
rows in total, 582 from officer `d56ef9` (expected tester), last one at 2026-12-21 10:24:52 UTC. Run read-only:

```sql
select date_trunc('hour', created_at) h, actor_user_id, target_id, count(*)
from audit_log where action = 'document.view_denied' and created_at > now() - interval '24 hours'
group by 1, 2, 3 order by 1 desc, 4 desc;
```
Healthy: at most a handful of rows per actor and document per click, no bursts of dozens within a minute.
Investigate if one actor and document pass 10 rows in 5 minutes.
