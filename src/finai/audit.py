"""Hash-chained, append-only audit log. Each entry's hash covers the previous entry's hash, so
editing or deleting any row breaks every hash after it and `verify()` names the first bad row.

Details are written through the output gate first: the log never holds a raw identifier.
"""

import hashlib
import json
from datetime import UTC, datetime

from finai.db import Database
from finai.gates import pii_guard

GENESIS = "0" * 64


def _digest(
    prev: str,
    actor: str | None,
    role: str | None,
    action: str,
    target: str | None,
    details: str,
    created_at: str,
) -> str:
    body = json.dumps([prev, actor, role, action, target, details, created_at], sort_keys=True)
    return hashlib.sha256(body.encode()).hexdigest()


class AuditLog:
    def __init__(self, db: Database):
        self.db = db

    def append(
        self,
        actor_user_id: str | None,
        actor_role: str | None,
        action: str,
        target_id: str | None = None,
        details: dict | None = None,
    ) -> str:
        safe = json.dumps(pii_guard(details or {}), sort_keys=True, default=str)
        now = datetime.now(UTC).isoformat()
        with self.db.tx("audit"):  # read-last then insert must not interleave
            last = self.db.run("SELECT entry_hash FROM audit_log ORDER BY id DESC LIMIT 1")
            prev = last[0]["entry_hash"] if last else GENESIS
            h = _digest(prev, actor_user_id, actor_role, action, target_id, safe, now)
            self.db.run(
                "INSERT INTO audit_log(actor_user_id,actor_role,action,target_id,details_json,"
                "prev_hash,entry_hash,created_at) VALUES(?,?,?,?,?,?,?,?)",
                (actor_user_id, actor_role, action, target_id, safe, prev, h, now),
            )
        return h

    def entries(self, limit: int = 200, offset: int = 0) -> list[dict]:
        rows = self.db.run(
            "SELECT * FROM audit_log ORDER BY id DESC LIMIT ? OFFSET ?", (limit, offset)
        )
        return [{**dict(r), "details": json.loads(r["details_json"] or "{}")} for r in rows]

    def entries_for(self, target_id: str, limit: int = 30) -> list[dict]:
        rows = self.db.run(
            "SELECT * FROM audit_log WHERE target_id=? ORDER BY id DESC LIMIT ?", (target_id, limit)
        )
        return [{**dict(r), "details": json.loads(r["details_json"] or "{}")} for r in rows]

    def verify(self) -> dict:
        prev, n = GENESIS, 0
        for r in self.db.run("SELECT * FROM audit_log ORDER BY id"):
            n += 1
            want = _digest(
                prev,
                r["actor_user_id"],
                r["actor_role"],
                r["action"],
                r["target_id"],
                r["details_json"] or "",
                r["created_at"],
            )
            if r["prev_hash"] != prev or r["entry_hash"] != want:
                return {"ok": False, "entries": n, "first_bad_id": r["id"]}
            prev = r["entry_hash"]
        return {"ok": True, "entries": n, "first_bad_id": None}
