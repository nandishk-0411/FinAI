"""Durable job queue on the existing Database seam (SQLite offline, Supabase Postgres online).

Guarantees:
- idempotent enqueue: one job per (application, document, sha256, pipeline version);
- atomic claim: Postgres uses FOR UPDATE SKIP LOCKED, SQLite serialises behind its connection
  lock, so two workers never hold the same job;
- renewable leases with fencing: heartbeat/checkpoint/finish only succeed for the current lease
  owner, so a worker that was presumed dead cannot overwrite its replacement;
- crash recovery: an expired lease makes the job claimable again; each claim counts an attempt;
- bounded retries: after `max_attempts` (3), or on a non-retryable error, the job becomes
  `needs_human` and the case goes to a person instead of looping.
Failure details are short sanitised sentences and codes, never document text.
"""

from __future__ import annotations

import json
import os
from datetime import UTC, datetime, timedelta

from finai.ai import PIPELINE_VERSION
from finai.ids import opaque_id

STAGES = (
    "queued",
    "reading",
    "privacy_check",
    "smart_checking",
    "investigation",
    "case_preparation",
    "officer_review",
)
NON_RETRYABLE = frozenset(
    {
        "privacy_blocked",
        "stale_version",
        "unauthorized",
        "unsupported",
        "password_protected",
        "corrupt",
        "rejected",
    }
)


def _now() -> datetime:
    return datetime.now(UTC)


def _iso(d: datetime) -> str:
    return d.isoformat()


def held_cases() -> list[str]:
    """Cases the owner has blocked: nothing in them is read, checked or handed to anyone by itself,
    whatever is uploaded or clicked (FINAI_HOLD_CASES, case numbers with commas)."""
    return os.environ.get("FINAI_HOLD_CASES", "").replace(",", " ").split()


class JobQueue:
    def __init__(self, db, *, lease_seconds: int = 120, max_attempts: int = 3, clock=_now):
        self.db, self.lease, self.max_attempts, self.clock = db, lease_seconds, max_attempts, clock

    def enqueue(
        self,
        application_id: str,
        document_id: str,
        version: int,
        sha256: str,
        pipeline_version: str = PIPELINE_VERSION,
    ) -> tuple[str, bool]:
        """Returns (job_id, created). A repeat for the same file version returns the existing job."""
        now = _iso(self.clock())
        jid = opaque_id("job")
        rows = self.db.run(
            "INSERT INTO processing_jobs(id,application_id,document_id,document_version,document_sha256,"
            "pipeline_version,stage,status,attempts,max_attempts,next_attempt_at,created_at,updated_at) "
            "VALUES(?,?,?,?,?,?,'queued','queued',0,?,?,?,?) "
            "ON CONFLICT(application_id,document_id,document_sha256,pipeline_version) DO NOTHING RETURNING id",
            (
                jid,
                application_id,
                document_id,
                version,
                sha256,
                pipeline_version,
                self.max_attempts,
                now,
                now,
                now,
            ),
        )
        if rows:
            return rows[0]["id"], True
        old = self.db.run(
            "SELECT id FROM processing_jobs WHERE application_id=? AND document_id=? AND document_sha256=? "
            "AND pipeline_version=?",
            (application_id, document_id, sha256, pipeline_version),
        )
        return old[0]["id"], False

    def _exhaust_expired(self, now: str) -> None:
        self.db.run(
            "UPDATE processing_jobs SET status='needs_human', failure_code='retries_exhausted', "
            "failure_detail='Processing stopped repeatedly; a person will review this file.', "
            "lease_owner=NULL, completed_at=?, updated_at=? "
            "WHERE status='running' AND lease_expires_at<? AND attempts>=max_attempts",
            (now, now, now),
        )

    def claim(self, worker_id: str) -> dict | None:
        n = self.clock()
        now, until = _iso(n), _iso(n + timedelta(seconds=self.lease))
        self._exhaust_expired(now)
        skip = " FOR UPDATE SKIP LOCKED" if getattr(self.db, "is_pg", False) else ""
        held = held_cases()
        block = f"j.application_id NOT IN ({','.join('?' * len(held))}) AND " if held else ""
        rows = self.db.run(
            "UPDATE processing_jobs SET status='running', lease_owner=?, lease_expires_at=?, "
            "attempts=attempts+1, updated_at=? WHERE id=(SELECT j.id FROM processing_jobs j WHERE "
            f"{block}((j.status='queued' AND j.next_attempt_at<=?) "
            "OR (j.status='running' AND j.lease_expires_at<?)) "
            # one paper per application in turn: a case with twenty papers never holds up the others
            "ORDER BY (SELECT MAX(d.completed_at) FROM processing_jobs d "
            "WHERE d.application_id=j.application_id) NULLS FIRST, j.created_at "
            f"LIMIT 1{skip}) RETURNING *",
            (worker_id, until, now, *held, now, now),
        )
        return dict(rows[0]) if rows else None

    def _owned(self, sql_set: str, args: tuple, job_id: str, worker_id: str) -> bool:
        rows = self.db.run(
            f"UPDATE processing_jobs SET {sql_set}, updated_at=? WHERE id=? AND lease_owner=? AND status='running' RETURNING id",
            (*args, _iso(self.clock()), job_id, worker_id),
        )
        return bool(rows)

    def heartbeat(self, job_id: str, worker_id: str) -> bool:
        return self._owned(
            "lease_expires_at=?",
            (_iso(self.clock() + timedelta(seconds=self.lease)),),
            job_id,
            worker_id,
        )

    def checkpoint(self, job_id: str, worker_id: str, stage: str, data: dict | None = None) -> bool:
        if stage not in STAGES:
            raise ValueError("unknown stage")
        cp = json.dumps(data or {}, default=str)
        return self._owned(
            "stage=?, checkpoint_json=?, lease_expires_at=?",
            (stage, cp, _iso(self.clock() + timedelta(seconds=self.lease))),
            job_id,
            worker_id,
        )

    def succeed(self, job_id: str, worker_id: str) -> bool:
        now = _iso(self.clock())
        return self._owned(
            "status='succeeded', stage='officer_review', lease_owner=NULL, completed_at=?, failure_code=NULL",
            (now,),
            job_id,
            worker_id,
        )

    def fail(
        self, job_id: str, worker_id: str, code: str, detail: str, *, retryable: bool = True
    ) -> str:
        """Returns the new status: queued (will retry), needs_human, or '' if the lease was lost."""
        row = self.db.run(
            "SELECT attempts, max_attempts FROM processing_jobs WHERE id=? AND lease_owner=? AND status='running'",
            (job_id, worker_id),
        )
        if not row:
            return ""
        now = self.clock()
        if retryable and code not in NON_RETRYABLE and row[0]["attempts"] < row[0]["max_attempts"]:
            wait = min(300, 5 * 2 ** int(row[0]["attempts"]))
            ok = self._owned(
                "status='queued', lease_owner=NULL, failure_code=?, failure_detail=?, next_attempt_at=?",
                (code[:60], detail[:200], _iso(now + timedelta(seconds=wait))),
                job_id,
                worker_id,
            )
            return "queued" if ok else ""
        ok = self._owned(
            "status='needs_human', lease_owner=NULL, failure_code=?, failure_detail=?, completed_at=?",
            (code[:60], detail[:200], _iso(now)),
            job_id,
            worker_id,
        )
        return "needs_human" if ok else ""

    def hand_back(self, worker_id: str) -> int:
        """The reader is being stopped on purpose: its paper goes back to the queue and the
        interrupted attempt is not counted. A crash never gets here, so it still counts."""
        now = _iso(self.clock())
        return len(
            self.db.run(
                "UPDATE processing_jobs SET status='queued', stage='queued', attempts=attempts-1, "
                "lease_owner=NULL, lease_expires_at=NULL, next_attempt_at=?, updated_at=? "
                "WHERE lease_owner=? AND status='running' RETURNING id",
                (now, now, worker_id),
            )
        )

    def cancel(self, job_id: str, worker_id: str, code: str, detail: str) -> bool:
        """Stop a job that no longer applies (stale version, unauthorised): terminal, no human needed."""
        return self._owned(
            "status='failed', lease_owner=NULL, failure_code=?, failure_detail=?, completed_at=?",
            (code[:60], detail[:200], _iso(self.clock())),
            job_id,
            worker_id,
        )

    def for_application(self, application_id: str) -> list[dict]:
        rows = self.db.run(
            "SELECT id,document_id,document_version,stage,status,attempts,max_attempts,failure_code,failure_detail,"
            "created_at,updated_at,completed_at,pipeline_version FROM processing_jobs WHERE application_id=? ORDER BY created_at",
            (application_id,),
        )
        return [dict(r) for r in rows]

    def stats(self) -> dict:
        rows = self.db.run("SELECT status, COUNT(*) AS n FROM processing_jobs GROUP BY status")
        out = {s: 0 for s in ("queued", "running", "succeeded", "needs_human", "failed")}
        out.update({r["status"]: int(r["n"]) for r in rows})
        late = self.db.run(
            "SELECT COUNT(*) AS n FROM processing_jobs WHERE status='running' AND lease_expires_at<?",
            (_iso(self.clock()),),
        )
        out["expired_leases"] = int(late[0]["n"])
        retries = self.db.run(
            "SELECT COALESCE(SUM(attempts-1),0) AS n FROM processing_jobs WHERE attempts>1"
        )
        out["retries"] = int(retries[0]["n"])
        return out


def requeue_application(queue: JobQueue, application_id: str) -> int:
    """Officer asked for a fresh run (after a correction): reset this case's finished jobs."""
    rows = queue.db.run(
        "UPDATE processing_jobs SET status='queued', attempts=0, lease_owner=NULL, lease_expires_at=NULL, "
        "failure_code=NULL, failure_detail=NULL, completed_at=NULL, stage='queued', next_attempt_at=?, updated_at=? "
        "WHERE application_id=? AND status IN ('succeeded','needs_human','failed') RETURNING id",
        (_iso(queue.clock()), _iso(queue.clock()), application_id),
    )
    return len(rows)
