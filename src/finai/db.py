"""One database seam. SQLite (offline, tests) or Supabase Postgres (dev/production).

Repositories take a `Database` and write portable SQL with `?` placeholders; booleans and JSON
are always passed as parameters. `PgDatabase` rewrites `?` to `%s` and normalises rows (datetimes
to ISO strings, JSON to text) so the same repository code runs on both. The Postgres schema is
`supabase/migrations/0001_kycbot_schema.sql`; SQLite creates its schema below at start-up.
"""

import json
import sqlite3
import threading
from contextlib import contextmanager
from datetime import date, datetime
from pathlib import Path

from finai.ai.agentic_schema import DOC_COLUMNS
from finai.ai.agentic_schema import SCHEMA as _AGENTIC_SCHEMA

SCHEMA = """
CREATE TABLE IF NOT EXISTS users(
  id TEXT PRIMARY KEY, email TEXT UNIQUE NOT NULL, full_name TEXT NOT NULL,
  password_hash TEXT NOT NULL, role TEXT NOT NULL, staff_level TEXT, organization TEXT NOT NULL,
  branch TEXT, phone TEXT, is_active INTEGER NOT NULL DEFAULT 1,
  email_verified INTEGER NOT NULL DEFAULT 0, totp_secret TEXT,
  totp_enabled INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS officer_invite_codes(
  code TEXT PRIMARY KEY, branch TEXT, staff_level TEXT, created_by TEXT, used_by TEXT,
  expires_at TEXT, revoked_at TEXT, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS email_otp_codes(
  id TEXT PRIMARY KEY, user_id TEXT NOT NULL, code_hash TEXT NOT NULL, expires_at TEXT NOT NULL,
  used_at TEXT, attempts INTEGER NOT NULL DEFAULT 0);
CREATE INDEX IF NOT EXISTS otp_user ON email_otp_codes(user_id);
CREATE TABLE IF NOT EXISTS packets(
  packet_id TEXT PRIMARY KEY, owner TEXT NOT NULL, owner_label TEXT NOT NULL DEFAULT '',
  eval_date TEXT NOT NULL, name TEXT NOT NULL DEFAULT '', folder TEXT,
  result_json TEXT NOT NULL, created_at TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS packets_owner ON packets(owner);
CREATE TABLE IF NOT EXISTS decisions(
  packet_id TEXT NOT NULL, seq INTEGER NOT NULL, decision TEXT NOT NULL, reason TEXT NOT NULL,
  officer TEXT NOT NULL, recorded_at TEXT NOT NULL, PRIMARY KEY(packet_id, seq));
CREATE TABLE IF NOT EXISTS packet_documents(
  packet_id TEXT NOT NULL, owner_user_id TEXT NOT NULL, filename TEXT NOT NULL,
  size INTEGER NOT NULL, sha256 TEXT NOT NULL, storage_backend TEXT NOT NULL,
  storage_key TEXT NOT NULL, created_at TEXT NOT NULL, PRIMARY KEY(packet_id, filename));
CREATE TABLE IF NOT EXISTS applications(
  id TEXT PRIMARY KEY, owner_user_id TEXT NOT NULL, business_key TEXT NOT NULL,
  business_name TEXT NOT NULL, journey_type TEXT NOT NULL, assigned_branch TEXT,
  assigned_officer_id TEXT, status TEXT NOT NULL, created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS applications_owner ON applications(owner_user_id);
CREATE TABLE IF NOT EXISTS documents(
  id TEXT PRIMARY KEY, application_id TEXT NOT NULL, owner_user_id TEXT NOT NULL,
  original_filename TEXT NOT NULL, storage_path TEXT NOT NULL, mime_type TEXT NOT NULL,
  size_bytes INTEGER NOT NULL, sha256 TEXT NOT NULL, created_at TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS documents_app ON documents(application_id);
CREATE TABLE IF NOT EXISTS agent_runs(
  id TEXT PRIMARY KEY, application_id TEXT UNIQUE NOT NULL, smart_checker_json TEXT,
  reader_json TEXT, investigator_json TEXT, case_partner_json TEXT, officer_overrides_json TEXT,
  updated_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS case_memory_chunks(
  id TEXT PRIMARY KEY, business_key TEXT NOT NULL, application_id TEXT, visit_label TEXT NOT NULL,
  source_type TEXT NOT NULL, sanitized_content TEXT NOT NULL, embedding TEXT NOT NULL,
  created_at TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS memory_business ON case_memory_chunks(business_key);
CREATE TABLE IF NOT EXISTS chat_messages(
  id TEXT PRIMARY KEY, application_id TEXT NOT NULL, audience TEXT NOT NULL,
  sender_role TEXT NOT NULL, sender_user_id TEXT, body TEXT NOT NULL,
  is_draft INTEGER NOT NULL DEFAULT 0, escalated_to_officer INTEGER NOT NULL DEFAULT 0,
  citations_json TEXT, created_at TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS chat_app ON chat_messages(application_id);
CREATE TABLE IF NOT EXISTS mcp_traces(
  id TEXT PRIMARY KEY, application_id TEXT, caller TEXT NOT NULL, tool_name TEXT NOT NULL,
  inputs_json TEXT, gate_1_result TEXT, gate_2_result TEXT, status TEXT NOT NULL,
  output_preview TEXT, duration_ms INTEGER, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS audit_log(
  id INTEGER PRIMARY KEY AUTOINCREMENT, actor_user_id TEXT, actor_role TEXT, action TEXT NOT NULL,
  target_id TEXT, details_json TEXT, prev_hash TEXT NOT NULL, entry_hash TEXT NOT NULL,
  created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS system_settings(key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS auth_sessions(
  id TEXT PRIMARY KEY, user_id TEXT NOT NULL, family_id TEXT NOT NULL,
  token_hash TEXT UNIQUE NOT NULL, created_at TEXT NOT NULL, expires_at TEXT NOT NULL,
  revoked_at TEXT, replaced_by TEXT);
CREATE INDEX IF NOT EXISTS auth_sessions_user ON auth_sessions(user_id);
CREATE TABLE IF NOT EXISTS google_identities(
  subject TEXT PRIMARY KEY, user_id TEXT UNIQUE NOT NULL REFERENCES users(id));
CREATE TABLE IF NOT EXISTS rate_limits(
  bucket TEXT NOT NULL, key TEXT NOT NULL, window_start INTEGER NOT NULL,
  hits INTEGER NOT NULL DEFAULT 0, expires_at INTEGER NOT NULL,
  PRIMARY KEY (bucket, key, window_start));
CREATE TABLE IF NOT EXISTS case_events(
  id TEXT PRIMARY KEY, application_id TEXT NOT NULL, document_id TEXT, stage TEXT NOT NULL,
  detail TEXT, created_at TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS case_events_app ON case_events(application_id);
CREATE TABLE IF NOT EXISTS processing_jobs(
  id TEXT PRIMARY KEY, application_id TEXT NOT NULL, document_id TEXT NOT NULL,
  document_version INTEGER NOT NULL DEFAULT 1, document_sha256 TEXT NOT NULL,
  pipeline_version TEXT NOT NULL, stage TEXT NOT NULL DEFAULT 'queued',
  status TEXT NOT NULL DEFAULT 'queued', attempts INTEGER NOT NULL DEFAULT 0,
  max_attempts INTEGER NOT NULL DEFAULT 3, lease_owner TEXT, lease_expires_at TEXT,
  next_attempt_at TEXT NOT NULL, failure_code TEXT, failure_detail TEXT, checkpoint_json TEXT,
  created_at TEXT NOT NULL, updated_at TEXT NOT NULL, completed_at TEXT,
  UNIQUE(application_id, document_id, document_sha256, pipeline_version));
CREATE INDEX IF NOT EXISTS processing_jobs_claim ON processing_jobs(status, next_attempt_at);
CREATE TABLE IF NOT EXISTS document_extractions(
  id TEXT PRIMARY KEY, application_id TEXT NOT NULL, document_id TEXT NOT NULL,
  document_version INTEGER NOT NULL, document_sha256 TEXT NOT NULL, pipeline_version TEXT NOT NULL,
  status TEXT NOT NULL, doc_type TEXT NOT NULL DEFAULT 'unknown', result_json TEXT NOT NULL,
  superseded_at TEXT, created_at TEXT NOT NULL,
  UNIQUE(document_id, document_version, pipeline_version));
CREATE TABLE IF NOT EXISTS field_corrections(
  id TEXT PRIMARY KEY, application_id TEXT NOT NULL, document_id TEXT NOT NULL,
  evidence_id TEXT NOT NULL, field_name TEXT NOT NULL, original_value TEXT NOT NULL,
  corrected_value TEXT NOT NULL, reviewer_id TEXT NOT NULL, reason TEXT NOT NULL,
  created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS ai_case_results(
  application_id TEXT PRIMARY KEY, checks_json TEXT, outcome_json TEXT, briefing_json TEXT,
  status TEXT NOT NULL DEFAULT 'pending', mode TEXT NOT NULL DEFAULT 'rule_based', provider TEXT,
  model TEXT, pipeline_version TEXT, privacy_blocked INTEGER NOT NULL DEFAULT 0,
  updated_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS worker_heartbeats(
  worker_id TEXT PRIMARY KEY, last_seen TEXT NOT NULL, ocr_engine TEXT, ai_mode TEXT,
  jobs_done INTEGER NOT NULL DEFAULT 0);
"""

# Columns added after the first release; applied to an existing local SQLite file.
_USER_COLUMNS = (
    ("staff_level", "TEXT"),
    ("branch", "TEXT"),
    ("is_active", "INTEGER NOT NULL DEFAULT 1"),
)


_DOC_COLUMNS = (
    ("stage", "TEXT NOT NULL DEFAULT 'saved'"),
    ("stage_detail", "TEXT"),
    ("stage_at", "TEXT"),
    *DOC_COLUMNS,
)


def _plain(v):
    if isinstance(v, datetime | date):
        return v.isoformat()
    if isinstance(v, dict | list):
        return json.dumps(v)
    if v.__class__.__name__ in ("UUID", "Decimal"):
        return str(v)
    return v


class Database:
    is_pg = False
    emb_expr = "embedding"

    def __init__(self, path: str = ":memory:"):
        if path != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        # the local worker is a second process on this file: wait for its short writes
        self._c = sqlite3.connect(path, check_same_thread=False, timeout=30)
        if path != ":memory:":
            self._c.execute("PRAGMA journal_mode=WAL")
        self._c.row_factory = sqlite3.Row
        self._lock = threading.RLock()
        self._depth = 0
        with self._lock:
            self._migrate_legacy()
            self._c.executescript(SCHEMA)
            self._c.executescript(_AGENTIC_SCHEMA)
            cols = {r["name"] for r in self._c.execute("PRAGMA table_info(users)")}
            for name, decl in _USER_COLUMNS:
                if name not in cols:
                    self._c.execute(f"ALTER TABLE users ADD COLUMN {name} {decl}")
            acols = {r["name"] for r in self._c.execute("PRAGMA table_info(applications)")}
            if "entity_type" not in acols:
                self._c.execute("ALTER TABLE applications ADD COLUMN entity_type TEXT")
            dcols = {r["name"] for r in self._c.execute("PRAGMA table_info(documents)")}
            for name, decl in _DOC_COLUMNS:
                if name not in dcols:
                    self._c.execute(f"ALTER TABLE documents ADD COLUMN {name} {decl}")
            self._c.execute("UPDATE users SET role='owner' WHERE role='client'")
            self._c.commit()

    def _migrate_legacy(self) -> None:
        """First-release files had a packet-keyed `documents` table and an `otp_codes` table."""
        cols = {r["name"] for r in self._c.execute("PRAGMA table_info(documents)")}
        if "packet_id" in cols:
            self._c.execute("ALTER TABLE documents RENAME TO packet_documents")
        self._c.execute("DROP TABLE IF EXISTS otp_codes")

    def run(self, sql: str, args: tuple = ()) -> list[sqlite3.Row]:
        with self._lock:
            if self._depth:  # inside tx(): commit or roll back once, at the end
                return self._c.execute(sql, args).fetchall()
            with self._c:  # `with conn` commits or rolls back
                return self._c.execute(sql, args).fetchall()

    @contextmanager
    def tx(self, name: str = "global"):
        """Several statements as one atomic unit. `name` mirrors the Postgres advisory lock."""
        with self._lock:
            self._depth += 1
            try:
                yield
            except BaseException:
                if self._depth == 1:
                    self._c.rollback()
                raise
            else:
                if self._depth == 1:
                    self._c.commit()
            finally:
                self._depth -= 1


class PgDatabase:
    """Supabase Postgres through psycopg. Schema comes from the SQL migration, not from here."""

    is_pg = True
    emb_expr = "embedding::text AS embedding"

    def __init__(self, url: str):
        try:
            import psycopg
            from psycopg.rows import dict_row
        except ImportError:
            raise RuntimeError("Supabase Postgres needs: pip install 'finai[postgres]'") from None
        # Supavisor transaction pooling does not support session-level prepared statements.
        self._connect = lambda: psycopg.connect(
            url, autocommit=True, row_factory=dict_row, prepare_threshold=None
        )
        self._lock = threading.RLock()
        self._depth = 0
        self._c = self._connect()

    def run(self, sql: str, args: tuple = ()) -> list[dict]:
        sql = sql.replace("?", "%s")
        with self._lock:
            try:
                cur = self._c.execute(sql, args)
            except Exception as e:
                # serverless: the pooler may have dropped an idle connection. Never replay
                # inside a transaction: the dropped connection already rolled it back.
                if self._c.closed and not self._depth:
                    self._c = self._connect()
                    cur = self._c.execute(sql, args)
                else:
                    raise e
            rows = cur.fetchall() if cur.description else []
        return [{k: _plain(v) for k, v in r.items()} for r in rows]

    @contextmanager
    def tx(self, name: str = "global"):
        """A real transaction guarded by a Postgres advisory lock, so it holds across serverless
        instances (an in-process lock cannot). The lock is released on commit or rollback."""
        with self._lock:
            if self._c.closed and not self._depth:
                self._c = self._connect()
            self._depth += 1
            try:
                with self._c.transaction():
                    self._c.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (name,))
                    yield
            finally:
                self._depth -= 1


def make_database(cfg) -> "Database | PgDatabase":
    if cfg.use_supabase and cfg.database_url:
        return PgDatabase(cfg.database_url)
    return Database(cfg.db_path)
