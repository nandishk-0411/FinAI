"""Local SQLite schema for the agentic views. Postgres uses
supabase/migrations/20261222000100_agentic_views.sql instead (this is a no-op there)."""

from __future__ import annotations

SQLITE_SCHEMA = (
    """CREATE TABLE IF NOT EXISTS copilot_messages(
      id TEXT PRIMARY KEY, application_id TEXT NOT NULL, officer_id TEXT NOT NULL,
      role TEXT NOT NULL, body TEXT NOT NULL, citations_json TEXT, tools_json TEXT, mode TEXT,
      provider TEXT, model TEXT, flags_json TEXT, created_at TEXT NOT NULL)""",
    "CREATE INDEX IF NOT EXISTS copilot_messages_case ON copilot_messages(application_id, officer_id, created_at)",
    """CREATE TABLE IF NOT EXISTS kyc_reports(
      id TEXT PRIMARY KEY, application_id TEXT NOT NULL, version INTEGER NOT NULL,
      status TEXT NOT NULL, fingerprint TEXT NOT NULL, officer_json TEXT NOT NULL,
      customer_json TEXT NOT NULL, final_decision TEXT, narrative_mode TEXT NOT NULL DEFAULT 'deterministic',
      provider TEXT, model TEXT, pipeline_version TEXT, created_at TEXT NOT NULL,
      UNIQUE(application_id, version))""",
    """CREATE TABLE IF NOT EXISTS document_replacements(
      id TEXT PRIMARY KEY, application_id TEXT NOT NULL, old_document_id TEXT NOT NULL,
      new_document_id TEXT NOT NULL, old_filename TEXT NOT NULL, old_sha256 TEXT NOT NULL,
      old_size_bytes INTEGER NOT NULL DEFAULT 0, old_doc_type TEXT, old_uploaded_at TEXT,
      old_summary_json TEXT, reason TEXT, replaced_by TEXT, replaced_at TEXT NOT NULL)""",
    "CREATE INDEX IF NOT EXISTS document_replacements_app ON document_replacements(application_id)",
    """CREATE TABLE IF NOT EXISTS document_replacement_requests(
      id TEXT PRIMARY KEY, application_id TEXT NOT NULL, document_id TEXT NOT NULL,
      reason TEXT NOT NULL, subject_key TEXT NOT NULL, requested_by TEXT NOT NULL,
      created_at TEXT NOT NULL, UNIQUE(application_id, subject_key))""",
    "CREATE INDEX IF NOT EXISTS document_replacement_requests_app ON document_replacement_requests(application_id)",
    """CREATE TABLE IF NOT EXISTS derivative_cache(
      id TEXT PRIMARY KEY, application_id TEXT NOT NULL, document_id TEXT NOT NULL,
      document_sha256 TEXT NOT NULL, generator TEXT NOT NULL, media_type TEXT NOT NULL,
      data BLOB NOT NULL, report_json TEXT, created_at TEXT NOT NULL,
      UNIQUE(document_id, document_sha256, generator))""",
)


def ensure_schema(db) -> None:
    if getattr(db, "is_pg", False):
        return
    for stmt in SQLITE_SCHEMA:
        db.run(stmt)
