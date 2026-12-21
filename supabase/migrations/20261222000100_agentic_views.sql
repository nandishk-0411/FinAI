-- Agentic case views: officer copilot history, consolidated KYC reports, document replacement
-- history and cached redacted derivatives. Additive and idempotent. NOT applied to production.
-- Server-only like every other table: RLS on, NO policies, so the browser keys read nothing.

create table if not exists copilot_messages(
  id text primary key,
  application_id text not null references applications(id) on delete cascade,
  officer_id text not null,
  role text not null check (role in ('officer','assistant')),
  body text not null,                       -- privacy-filtered: no raw Aadhaar/phone/email
  citations_json text,                      -- only evidence ids that exist in this case
  tools_json text,                          -- names + counts of read-only tools used, no content
  mode text,                                -- model | deterministic | sample | unavailable
  provider text, model text,
  flags_json text,                          -- e.g. dropped fabricated citations, injection ignored
  created_at timestamptz not null default now()
);
create index if not exists copilot_messages_case on copilot_messages(application_id, officer_id, created_at);

create table if not exists kyc_reports(
  id text primary key,
  application_id text not null references applications(id) on delete cascade,
  version integer not null,
  status text not null check (status in ('interim','final')),
  fingerprint text not null,                -- hash of the stored facts the report was built from
  officer_json text not null,
  customer_json text not null,
  final_decision text,
  narrative_mode text not null default 'deterministic',
  provider text, model text, pipeline_version text,
  created_at timestamptz not null default now(),
  unique (application_id, version)
);
create index if not exists kyc_reports_app on kyc_reports(application_id, version);

create table if not exists document_replacements(
  id text primary key,
  application_id text not null references applications(id) on delete cascade,
  old_document_id text not null,
  new_document_id text not null,
  old_filename text not null,
  old_sha256 text not null,
  old_size_bytes integer not null default 0,
  old_doc_type text,
  old_uploaded_at text,
  old_summary_json text,                    -- masked reading summary of the replaced version
  reason text,
  replaced_by text,                         -- owner user id
  replaced_at timestamptz not null default now()
);
create index if not exists document_replacements_app on document_replacements(application_id);

create table if not exists derivative_cache(
  id text primary key,
  application_id text not null references applications(id) on delete cascade,
  document_id text not null,
  document_sha256 text not null,
  generator text not null,                  -- which redactor produced it
  media_type text not null,
  data bytea not null,                      -- image-only redacted output, never the original
  report_json text,
  created_at timestamptz not null default now(),
  unique (document_id, document_sha256, generator)
);

alter table copilot_messages enable row level security;
alter table kyc_reports enable row level security;
alter table document_replacements enable row level security;
alter table derivative_cache enable row level security;
