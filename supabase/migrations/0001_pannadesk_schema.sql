-- PannaDesk schema. Apply to a Supabase project (SQL editor, `supabase db push`, or the MCP plugin).
-- All tables have RLS enabled and NO policies: the browser (anon/authenticated keys) can read
-- nothing. Only the server, using the service-role key / direct DB connection, touches them.
create extension if not exists vector;

create table if not exists users(
  id text primary key, full_name text not null, email text unique not null,
  password_hash text not null,
  role text not null check (role in ('owner','officer','manager')),
  staff_level text check (staff_level in ('junior_reviewer','credit_officer','auditor')),
  organization text not null, branch text, phone text,
  is_active boolean not null default true, email_verified boolean not null default false,
  totp_secret text, totp_enabled boolean not null default false,
  created_at timestamptz not null default now());

create table if not exists officer_invite_codes(
  code text primary key, branch text,
  staff_level text check (staff_level in ('junior_reviewer','credit_officer','auditor')),
  created_by text references users(id), used_by text references users(id),
  expires_at timestamptz, revoked_at timestamptz, created_at timestamptz not null default now());

create table if not exists email_otp_codes(
  id text primary key, user_id text not null references users(id) on delete cascade,
  code_hash text not null, expires_at timestamptz not null, used_at timestamptz,
  attempts integer not null default 0);
create index if not exists otp_user on email_otp_codes(user_id);

create table if not exists applications(
  id text primary key, owner_user_id text not null references users(id),
  business_key text not null, business_name text not null,
  journey_type text not null check (journey_type in ('full_onboarding','light_loan_review')),
  assigned_branch text, assigned_officer_id text references users(id),
  status text not null, created_at timestamptz not null default now(),
  updated_at timestamptz not null default now());
create index if not exists applications_owner on applications(owner_user_id);

create table if not exists documents(
  id text primary key, application_id text not null references applications(id) on delete cascade,
  owner_user_id text not null references users(id), original_filename text not null,
  storage_path text not null, mime_type text not null, size_bytes integer not null,
  sha256 text not null, created_at timestamptz not null default now());
create index if not exists documents_app on documents(application_id);

create table if not exists agent_runs(
  id text primary key, application_id text unique not null references applications(id) on delete cascade,
  smart_checker_json jsonb, reader_json jsonb, investigator_json jsonb, case_partner_json jsonb,
  officer_overrides_json jsonb, updated_at timestamptz not null default now());

-- strictly masked text only: zero raw PII (enforced in code by the Privacy Shield before insert)
create table if not exists case_memory_chunks(
  id text primary key, business_key text not null, application_id text,
  visit_label text not null, source_type text not null, sanitized_content text not null,
  embedding vector(384) not null, created_at timestamptz not null default now());
create index if not exists memory_business on case_memory_chunks(business_key);

create table if not exists chat_messages(
  id text primary key, application_id text not null references applications(id) on delete cascade,
  audience text not null check (audience in ('owner','officer')),
  sender_role text not null, sender_user_id text, body text not null,
  is_draft boolean not null default false, escalated_to_officer boolean not null default false,
  citations_json jsonb, created_at timestamptz not null default now());
create index if not exists chat_app on chat_messages(application_id);

create table if not exists mcp_traces(
  id text primary key, application_id text, caller text not null, tool_name text not null,
  inputs_json jsonb, gate_1_result text, gate_2_result text, status text not null,
  output_preview text, duration_ms integer, created_at timestamptz not null default now());

create table if not exists audit_log(
  id bigserial primary key, actor_user_id text, actor_role text, action text not null,
  target_id text, details_json text, prev_hash text not null, entry_hash text not null,
  created_at text not null);

create table if not exists system_settings(key text primary key, value text not null);

-- legacy packet flow (first release)
create table if not exists packets(
  packet_id text primary key, owner text not null, owner_label text not null default '',
  eval_date text not null, name text not null default '', folder text, result_json text not null,
  created_at text not null);
create table if not exists decisions(
  packet_id text not null, seq integer not null, decision text not null, reason text not null,
  officer text not null, recorded_at text not null, primary key(packet_id, seq));
create table if not exists packet_documents(
  packet_id text not null, owner_user_id text not null, filename text not null, size integer not null,
  sha256 text not null, storage_backend text not null, storage_key text not null,
  created_at text not null, primary key(packet_id, filename));

do $$ declare t text; begin
  foreach t in array array['users','officer_invite_codes','email_otp_codes','applications','documents',
    'agent_runs','case_memory_chunks','chat_messages','mcp_traces','audit_log','system_settings',
    'packets','decisions','packet_documents'] loop
    execute format('alter table %I enable row level security', t);
  end loop; end $$;

-- private bucket, server-only (no storage.objects policies are created)
insert into storage.buckets(id, name, public, file_size_limit)
values ('pannadesk-documents','pannadesk-documents', false, 10485760)
on conflict (id) do update set public = false, file_size_limit = 10485760;
