-- AI/OCR pipeline: durable jobs, per-version extraction results, officer corrections, worker heartbeats.
-- Server-only like every other table: RLS on, NO policies, so the browser keys read nothing.
-- Additive and idempotent. Safe to apply to a staging project first; nothing here is destructive.

create table if not exists processing_jobs(
  id text primary key,
  application_id text not null references applications(id) on delete cascade,
  document_id text not null references documents(id) on delete cascade,
  document_version integer not null default 1,
  document_sha256 text not null,
  pipeline_version text not null,
  stage text not null default 'queued',          -- queued|reading|privacy_check|smart_checking|investigation|case_preparation|officer_review
  status text not null default 'queued' check (status in ('queued','running','succeeded','needs_human','failed')),
  attempts integer not null default 0,
  max_attempts integer not null default 3,
  lease_owner text,
  lease_expires_at timestamptz,
  next_attempt_at timestamptz not null default now(),
  failure_code text,                              -- short machine code, never document text
  failure_detail text,                            -- sanitised sentence, never document text
  checkpoint_json text,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  completed_at timestamptz,
  -- idempotency: one job per exact file version and pipeline version
  unique (application_id, document_id, document_sha256, pipeline_version)
);
create index if not exists processing_jobs_claim on processing_jobs(status, next_attempt_at);
create index if not exists processing_jobs_app on processing_jobs(application_id);

create table if not exists document_extractions(
  id text primary key,
  application_id text not null references applications(id) on delete cascade,
  document_id text not null references documents(id) on delete cascade,
  document_version integer not null,
  document_sha256 text not null,
  pipeline_version text not null,
  status text not null,                           -- ReadStatus value
  doc_type text not null default 'unknown',
  result_json text not null,                      -- ReadDocument pages + ExtractedField list (no raw Aadhaar)
  superseded_at timestamptz,                      -- set when a newer version of the file replaces this
  created_at timestamptz not null default now(),
  unique (document_id, document_version, pipeline_version)
);
create index if not exists document_extractions_app on document_extractions(application_id);

create table if not exists field_corrections(
  id text primary key,
  application_id text not null references applications(id) on delete cascade,
  document_id text not null,
  evidence_id text not null,
  field_name text not null,
  original_value text not null,                   -- the extraction is never overwritten
  corrected_value text not null,
  reviewer_id text not null,
  reason text not null,
  created_at timestamptz not null default now()
);
create index if not exists field_corrections_app on field_corrections(application_id);

create table if not exists worker_heartbeats(
  worker_id text primary key,
  last_seen timestamptz not null default now(),
  ocr_engine text, ai_mode text, jobs_done integer not null default 0
);

create table if not exists ai_case_results(
  application_id text primary key references applications(id) on delete cascade,
  checks_json text, outcome_json text, briefing_json text,
  status text not null default 'pending', mode text not null default 'rule_based',
  provider text, model text, pipeline_version text, privacy_blocked boolean not null default false,
  updated_at timestamptz not null default now());
alter table ai_case_results enable row level security;
alter table processing_jobs enable row level security;
alter table document_extractions enable row level security;
alter table field_corrections enable row level security;
alter table worker_heartbeats enable row level security;
