# Rate limiting

Counters are shared by every backend instance through the application database (no extra paid service).
Code: `src/finai/ratelimit.py`. Table and privileges: `supabase/migrations/20261221120000_rate_limits.sql`.

## Budgets (`finai.ratelimit.LIMITS`, hits per window)
| Bucket | Key | Limit | Applies to |
|---|---|---|---|
| `ceiling` | client address | 600 / 60 s | every limited call: the abuse backstop |
| `signin` | client address | 60 / 60 s | register, sign-in, OTP, Google start and callback |
| `refresh_ip` | client address | 120 / 60 s | session refresh and the page-load probe |
| `refresh_session` | refresh cookie | 20 / 60 s | one session cannot hammer refresh |
| `user_write` | signed-in user id | 30 / 60 s | uploads, analysis, chat posts |
| `user_originals` | signed-in user id | 60 / 60 s | original-document views |

Sign-in, refresh and per-user budgets are independent, so many people refreshing behind one office address
cannot lock others out of signing in. The per-cookie bucket is only a fairness limit: a client that invents
cookies is still held by the address bucket and the ceiling. Per-user buckets use the id from a verified session,
never a value supplied by the client, and unauthenticated requests are rejected before they are counted.

## How it works
- One atomic `INSERT .. ON CONFLICT DO UPDATE .. RETURNING` per hit (no read-then-write race), then a read of
  the previous window. The decision is a sliding-window estimate, so a burst across a window boundary gets no
  fresh budget.
- Keys are HMAC-SHA256 of the identifier with the server secret: no raw IP address or email is stored.
- Every 429 carries `Retry-After` (seconds to the end of the current window).
- Expiry: rows are deleted two windows after they start, opportunistically (about 2% of hits) and by
  `SharedLimiter.cleanup()`. Optional `pg_cron` job is in the migration comments.
- Client address: on Vercel only `x-vercel-forwarded-for` (Vercel sets and overwrites it). Everywhere else the
  socket peer is used and forwarding headers are ignored, so they cannot choose a bucket.
- The table has RLS on and no grants for `anon` or `authenticated`; only the backend (service role / database URL)
  can touch it. A test connects as both roles and expects `permission denied` for select, insert, update, delete.

## Failure policy
If the shared counter is unavailable (database down, table not yet migrated), the limiter does **not** fail
open to unlimited and does **not** take the site down. It falls back to a per-instance in-memory limit with the
same numbers (weaker, because each instance counts alone) and logs only the error type, never the message. If
the database itself is down, authentication fails anyway. Deploying the code before the migration is safe for
this reason: it simply runs in the fallback mode until the table exists.

## Known limits
- The account lockout for password sign-in (5 failures per 15 minutes) is still per instance, but password
  sign-in is disabled in Google-only mode.
- A shared office address gets one 60/min sign-in budget (each Google sign-in uses two calls). Raise
  `LIMITS["signin"]` if a branch signs in many people at once.
- For volumetric DDoS, add a Vercel Firewall rule; this limiter protects the application, not the network edge.

## Applying to production (owner)
Migration only creates a new table; nothing existing changes. Apply
`20261221120000_rate_limits.sql` with the Supabase SQL editor or `supabase db push` before or after the deploy.
