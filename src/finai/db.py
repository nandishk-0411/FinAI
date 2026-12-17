"""One SQLite file behind a small lock. Repositories take a `Database`, so moving to Postgres
(Supabase) later means swapping the repository classes, not the routes."""

import sqlite3
import threading
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS users(
  id TEXT PRIMARY KEY, email TEXT UNIQUE NOT NULL, full_name TEXT NOT NULL,
  password_hash TEXT NOT NULL, role TEXT NOT NULL, organization TEXT NOT NULL,
  phone TEXT, email_verified INTEGER NOT NULL DEFAULT 0, totp_secret TEXT,
  totp_enabled INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS otp_codes(
  user_id TEXT PRIMARY KEY, code_hash TEXT NOT NULL, expires_at TEXT NOT NULL,
  attempts INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS packets(
  packet_id TEXT PRIMARY KEY, owner TEXT NOT NULL, owner_label TEXT NOT NULL DEFAULT '',
  eval_date TEXT NOT NULL, name TEXT NOT NULL DEFAULT '', folder TEXT,
  result_json TEXT NOT NULL, created_at TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS packets_owner ON packets(owner);
CREATE TABLE IF NOT EXISTS decisions(
  packet_id TEXT NOT NULL, seq INTEGER NOT NULL, decision TEXT NOT NULL, reason TEXT NOT NULL,
  officer TEXT NOT NULL, recorded_at TEXT NOT NULL, PRIMARY KEY(packet_id, seq));
CREATE TABLE IF NOT EXISTS documents(
  packet_id TEXT NOT NULL, owner_user_id TEXT NOT NULL, filename TEXT NOT NULL,
  size INTEGER NOT NULL, sha256 TEXT NOT NULL, storage_backend TEXT NOT NULL,
  storage_key TEXT NOT NULL, created_at TEXT NOT NULL, PRIMARY KEY(packet_id, filename));
"""


class Database:
    def __init__(self, path: str = ":memory:"):
        if path != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self._c = sqlite3.connect(path, check_same_thread=False)
        self._c.row_factory = sqlite3.Row
        self._lock = threading.Lock()
        with self._lock:
            self._c.executescript(SCHEMA)

    def run(self, sql: str, args: tuple = ()) -> list[sqlite3.Row]:
        with self._lock, self._c:  # `with conn` commits or rolls back
            return self._c.execute(sql, args).fetchall()
