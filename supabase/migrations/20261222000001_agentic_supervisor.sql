-- Agentic orchestration: supervisor runs/actions, automatic officer assignment, communication log,
-- notifications, role-migration plan, recommendation overrides, document versions.
-- Additive and idempotent. NOT applied to production by this change: review, then apply to staging first.
-- Server-only like every other table: RLS on, NO policies, so browser keys read nothing.

alter table documents add column if not exists superseded_at timestamptz;
alter table documents add column if not exists replaces_document_id text;

create table if not exists officer_profiles(
  user_id text primary key references users(id) on delete cascade,
  availability text not null default 'available' check (availability in ('available','busy','away')),
  max_open_cases integer not null default 15,
  team text, last_assigned_at timestamptz,
  updated_at timestamptz not null default now());

create table if not exists case_assignments(
  application_id text primary key references applications(id) on delete cascade,
  state text not null check (state in ('assigned','pending_assignment')),
  officer_id text, complexity text, due_at timestamptz, pending_since timestamptz,
  retry_count integer not null default 0, last_attempt_at timestamptz, mode text,
  updated_at timestamptz not null default now());

create table if not exists assignment_events(
  id text primary key,
  application_id text not null references applications(id) on delete cascade,
  previous_officer_id text, new_officer_id text,
  kind text not null,                       -- auto | override | pending | release
  reason text, actor_user_id text, actor_role text,
  mode text not null,                       -- model | deterministic | sample | unavailable | human_review_required
  detail_json text, created_at timestamptz not null default now());
create index if not exists assignment_events_app on assignment_events(application_id);

create table if not exists supervisor_runs(
  id text primary key,
  application_id text unique not null references applications(id) on delete cascade,
  status text not null,                     -- queued | running | waiting | completed | escalated | failed
  trigger text not null default 'upload',
  iteration integer not null default 0, max_iterations integer not null default 12,
  retry_budget integer not null default 3, retries_used integer not null default 0,
  checkpoint_json text, last_state_hash text,
  lease_owner text, lease_expires_at timestamptz,
  next_tick_at timestamptz not null default now(),
  started_at timestamptz not null default now(), updated_at timestamptz not null default now(),
  completed_at timestamptz, stop_reason text);
create index if not exists supervisor_runs_due on supervisor_runs(status, next_tick_at);

create table if not exists agent_actions(
  id text primary key,
  run_id text not null references supervisor_runs(id) on delete cascade,
  application_id text not null references applications(id) on delete cascade,
  seq integer not null, action text not null, target text,
  evidence_json text, explanation text,     -- concise, evidence-based; never chain of thought
  mode text not null, fallback_reason text,
  status text not null,                     -- running | succeeded | failed | rejected | skipped | interrupted
  idempotency_key text unique not null,
  attempts integer not null default 0, max_attempts integer not null default 2,
  timeout_seconds integer not null default 30,
  result_json text, error_code text,
  created_at timestamptz not null default now(), started_at timestamptz, completed_at timestamptz);
create index if not exists agent_actions_app on agent_actions(application_id, seq);

create table if not exists communication_log(
  id text primary key,
  application_id text not null references applications(id) on delete cascade,
  message_id text, kind text not null,
  disposition text not null,                -- published | draft
  created_by text not null,                 -- e.g. agent:communication
  generation_mode text not null, template_id text,
  subject_key text not null, gate_result text,
  created_at timestamptz not null default now(),
  unique (application_id, subject_key));

create table if not exists notifications(
  id text primary key, user_id text not null, application_id text,
  kind text not null, body text not null,
  created_at timestamptz not null default now(), read_at timestamptz);
create index if not exists notifications_user on notifications(user_id, created_at);

create table if not exists role_migrations(
  id text primary key, user_id text not null,
  legacy_role text not null, proposed_role text not null,
  status text not null check (status in ('pending','approved','rejected')),
  approver_id text, reason text,
  created_at timestamptz not null default now(), decided_at timestamptz);

create table if not exists recommendation_overrides(
  id text primary key,
  application_id text not null references applications(id) on delete cascade,
  agent text not null, prior_json text, override_value text not null,
  reason text not null, actor_user_id text not null,
  created_at timestamptz not null default now());

create table if not exists document_versions(
  id text primary key,
  application_id text not null references applications(id) on delete cascade,
  logical_id text not null, document_id text not null unique, version integer not null,
  sha256 text not null, filename text not null,
  status text not null check (status in ('current','superseded')),
  superseded_by text, created_at timestamptz not null default now());
create index if not exists document_versions_logical on document_versions(logical_id);

do $$ declare t text; begin
  foreach t in array array['officer_profiles','case_assignments','assignment_events','supervisor_runs',
    'agent_actions','communication_log','notifications','role_migrations','recommendation_overrides',
    'document_versions'] loop
    execute format('alter table %I enable row level security', t);
  end loop; end $$;
