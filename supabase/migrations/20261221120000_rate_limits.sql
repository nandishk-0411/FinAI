-- Shared rate-limit counters, so limits hold across every serverless instance.
-- Fixed windows: one row per (bucket, hashed key, window). Keys are HMACs, never raw IPs or emails.
-- Written only by the backend (service role / database URL). RLS is on with no policies and every
-- grant to the browser roles is revoked, so anon and authenticated users cannot read or change it.
create table if not exists public.rate_limits (
  bucket       text    not null,
  key          text    not null,
  window_start bigint  not null,
  hits         integer not null default 0,
  expires_at   bigint  not null,
  primary key (bucket, key, window_start)
);
create index if not exists rate_limits_expires on public.rate_limits (expires_at);
alter table public.rate_limits enable row level security;
revoke all on table public.rate_limits from public;
revoke all on table public.rate_limits from anon, authenticated;
-- Cleanup is opportunistic from the backend. Optional, if pg_cron is enabled in Supabase:
--   select cron.schedule('rate-limits-cleanup', '*/10 * * * *',
--     $$ delete from public.rate_limits where expires_at < extract(epoch from now())::bigint $$);
