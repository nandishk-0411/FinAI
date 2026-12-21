create table if not exists public.google_identities (
  subject text primary key,
  user_id text not null unique references public.users(id) on delete cascade
);
alter table public.google_identities enable row level security;
revoke all on table public.google_identities from anon, authenticated;
