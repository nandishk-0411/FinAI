"""Tables for the agentic orchestration layer (supervisor, assignment, communication, roles).

SQLite DDL for local/test databases; the Postgres twin is
`supabase/migrations/20261222000001_agentic_supervisor.sql`. Additive only: nothing here alters or
drops an existing table (two nullable columns are added to `documents`, see `DOC_COLUMNS`).
"""

SCHEMA = """
CREATE TABLE IF NOT EXISTS officer_profiles(
  user_id TEXT PRIMARY KEY, availability TEXT NOT NULL DEFAULT 'available',
  max_open_cases INTEGER NOT NULL DEFAULT 15, team TEXT, last_assigned_at TEXT,
  updated_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS case_assignments(
  application_id TEXT PRIMARY KEY, state TEXT NOT NULL, officer_id TEXT, complexity TEXT,
  due_at TEXT, pending_since TEXT, retry_count INTEGER NOT NULL DEFAULT 0, last_attempt_at TEXT,
  mode TEXT, updated_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS assignment_events(
  id TEXT PRIMARY KEY, application_id TEXT NOT NULL, previous_officer_id TEXT,
  new_officer_id TEXT, kind TEXT NOT NULL, reason TEXT, actor_user_id TEXT, actor_role TEXT,
  mode TEXT NOT NULL, detail_json TEXT, created_at TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS assignment_events_app ON assignment_events(application_id);
CREATE TABLE IF NOT EXISTS supervisor_runs(
  id TEXT PRIMARY KEY, application_id TEXT UNIQUE NOT NULL, status TEXT NOT NULL,
  trigger TEXT NOT NULL DEFAULT 'upload', iteration INTEGER NOT NULL DEFAULT 0,
  max_iterations INTEGER NOT NULL DEFAULT 12, retry_budget INTEGER NOT NULL DEFAULT 3,
  retries_used INTEGER NOT NULL DEFAULT 0, checkpoint_json TEXT, last_state_hash TEXT,
  lease_owner TEXT, lease_expires_at TEXT, next_tick_at TEXT NOT NULL, started_at TEXT NOT NULL,
  updated_at TEXT NOT NULL, completed_at TEXT, stop_reason TEXT);
CREATE INDEX IF NOT EXISTS supervisor_runs_due ON supervisor_runs(status, next_tick_at);
CREATE TABLE IF NOT EXISTS agent_actions(
  id TEXT PRIMARY KEY, run_id TEXT NOT NULL, application_id TEXT NOT NULL, seq INTEGER NOT NULL,
  action TEXT NOT NULL, target TEXT, evidence_json TEXT, explanation TEXT,
  mode TEXT NOT NULL, fallback_reason TEXT, status TEXT NOT NULL,
  idempotency_key TEXT UNIQUE NOT NULL, attempts INTEGER NOT NULL DEFAULT 0,
  max_attempts INTEGER NOT NULL DEFAULT 2, timeout_seconds INTEGER NOT NULL DEFAULT 30,
  result_json TEXT, error_code TEXT, created_at TEXT NOT NULL, started_at TEXT,
  completed_at TEXT);
CREATE INDEX IF NOT EXISTS agent_actions_app ON agent_actions(application_id, seq);
CREATE TABLE IF NOT EXISTS communication_log(
  id TEXT PRIMARY KEY, application_id TEXT NOT NULL, message_id TEXT, kind TEXT NOT NULL,
  disposition TEXT NOT NULL, created_by TEXT NOT NULL, generation_mode TEXT NOT NULL,
  template_id TEXT, subject_key TEXT NOT NULL, gate_result TEXT, created_at TEXT NOT NULL,
  UNIQUE(application_id, subject_key));
CREATE TABLE IF NOT EXISTS notifications(
  id TEXT PRIMARY KEY, user_id TEXT NOT NULL, application_id TEXT, kind TEXT NOT NULL,
  body TEXT NOT NULL, created_at TEXT NOT NULL, read_at TEXT);
CREATE INDEX IF NOT EXISTS notifications_user ON notifications(user_id, created_at);
CREATE TABLE IF NOT EXISTS role_migrations(
  id TEXT PRIMARY KEY, user_id TEXT NOT NULL, legacy_role TEXT NOT NULL,
  proposed_role TEXT NOT NULL, status TEXT NOT NULL, approver_id TEXT, reason TEXT,
  created_at TEXT NOT NULL, decided_at TEXT);
CREATE TABLE IF NOT EXISTS recommendation_overrides(
  id TEXT PRIMARY KEY, application_id TEXT NOT NULL, agent TEXT NOT NULL, prior_json TEXT,
  override_value TEXT NOT NULL, reason TEXT NOT NULL, actor_user_id TEXT NOT NULL,
  created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS document_versions(
  id TEXT PRIMARY KEY, application_id TEXT NOT NULL, logical_id TEXT NOT NULL,
  document_id TEXT NOT NULL, version INTEGER NOT NULL, sha256 TEXT NOT NULL,
  filename TEXT NOT NULL, status TEXT NOT NULL, superseded_by TEXT, created_at TEXT NOT NULL,
  UNIQUE(document_id));
CREATE INDEX IF NOT EXISTS document_versions_logical ON document_versions(logical_id);
"""

# Nullable additions to the existing `documents` table (applied by ALTER on old SQLite files).
DOC_COLUMNS = (("superseded_at", "TEXT"), ("replaces_document_id", "TEXT"))
