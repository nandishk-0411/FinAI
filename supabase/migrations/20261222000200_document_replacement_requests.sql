-- An assigned officer asks the owner to replace ONE specific document (idempotent per document+reason).
-- The owner-visible message and notification go through communication_log / chat_messages / notifications.
create table if not exists document_replacement_requests(
  id text primary key,
  application_id text not null references applications(id) on delete cascade,
  document_id text not null,
  reason text not null,                     -- officer-written, already passed the owner-safe wording gates
  subject_key text not null,                -- officer_request:<document_id>:<hash of normalised reason>
  requested_by text not null,               -- officer user id
  created_at timestamptz not null default now(),
  unique (application_id, subject_key)
);
create index if not exists document_replacement_requests_app on document_replacement_requests(application_id);
alter table document_replacement_requests enable row level security;
