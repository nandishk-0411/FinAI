-- Refresh sessions (hashed, rotating, revocable) and durable per-document progress.
-- Additive and idempotent. RLS on, no policies: server-only, like every other table.
create table if not exists auth_sessions(
  id text primary key, user_id text not null references users(id) on delete cascade,
  family_id text not null, token_hash text unique not null,
  created_at timestamptz not null default now(), expires_at timestamptz not null,
  revoked_at timestamptz, replaced_by text);
create index if not exists auth_sessions_user on auth_sessions(user_id);

alter table documents add column if not exists stage text not null default 'saved';
alter table documents add column if not exists stage_detail text;
alter table documents add column if not exists stage_at timestamptz;

create table if not exists case_events(
  id text primary key, application_id text not null references applications(id) on delete cascade,
  document_id text, stage text not null, detail text,
  created_at timestamptz not null default now());
create index if not exists case_events_app on case_events(application_id);

alter table auth_sessions enable row level security;
alter table case_events enable row level security;
