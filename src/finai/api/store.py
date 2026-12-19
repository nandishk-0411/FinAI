"""Packet, decision and document-index stores. In-memory (tests, MCP) and SQLite (the API).

TODO(security-pass): encrypt result_json at rest and make the decision log tamper-evident.
"""

import json
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Protocol

from finai.agent1.schema import SanitizedPacket
from finai.agent2.ledger import Ledger
from finai.agent3.models import CaseBrief
from finai.db import Database
from finai.pipeline import PipelineResult


@dataclass
class PacketRecord:
    packet_id: str
    owner: str  # owner user id; "SEED-FIXTURE" for the preloaded fixtures
    eval_date: str
    result: PipelineResult
    folder: Path | None = None  # source files for the citation snippet; None: ask the storage
    name: str = ""  # human label; set for seeded fixtures
    owner_label: str = ""  # display name shown to officers
    created_at: str = field(default_factory=lambda: datetime.now(UTC).isoformat())


@dataclass(frozen=True)
class Decision:
    seq: int
    decision: str
    reason: str
    officer: str
    recorded_at: str


class PacketStore(Protocol):
    def put(self, rec: PacketRecord) -> None: ...
    def get(self, packet_id: str) -> PacketRecord | None: ...
    def all(self) -> list[PacketRecord]: ...
    def for_owner(self, owner: str) -> list[PacketRecord]: ...


class DecisionStore(Protocol):
    def append(self, packet_id: str, decision: str, reason: str, officer: str) -> Decision: ...
    def list(self, packet_id: str) -> list[Decision]: ...


@dataclass
class MemoryPacketStore:
    recs: dict[str, PacketRecord] = field(default_factory=dict)

    def put(self, rec):
        self.recs[rec.packet_id] = rec

    def get(self, packet_id):
        return self.recs.get(packet_id)

    def all(self):
        return list(self.recs.values())

    def for_owner(self, owner):
        return [r for r in self.recs.values() if r.owner == owner]


@dataclass
class MemoryDecisionStore:
    log: dict[str, list[Decision]] = field(default_factory=dict)

    def append(self, packet_id, decision, reason, officer):
        rows = self.log.setdefault(packet_id, [])
        d = Decision(len(rows) + 1, decision, reason, officer, datetime.now(UTC).isoformat())
        rows.append(d)  # append-only: no update or delete exists
        return d

    def list(self, packet_id):
        return list(self.log.get(packet_id, []))


def _dump(r: PipelineResult) -> str:
    return json.dumps({k: json.loads(getattr(r, k).model_dump_json()) for k in _PARTS})


_PARTS = {"packet": SanitizedPacket, "ledger": Ledger, "brief": CaseBrief}


def _load(s: str) -> PipelineResult:
    d = json.loads(s)
    return PipelineResult(**{k: cls.model_validate(d[k]) for k, cls in _PARTS.items()})


class SqlitePacketStore:
    def __init__(self, db: Database):
        self.db = db

    def put(self, rec):
        self.db.run(
            "INSERT INTO packets(packet_id,owner,owner_label,eval_date,name,folder,"
            "result_json,created_at) VALUES(?,?,?,?,?,?,?,?) ON CONFLICT(packet_id) DO UPDATE SET "
            "owner=excluded.owner, owner_label=excluded.owner_label, eval_date=excluded.eval_date, "
            "name=excluded.name, folder=excluded.folder, result_json=excluded.result_json, "
            "created_at=excluded.created_at",
            (
                rec.packet_id,
                rec.owner,
                rec.owner_label,
                rec.eval_date,
                rec.name,
                str(rec.folder) if rec.folder else None,
                _dump(rec.result),
                rec.created_at,
            ),
        )

    @staticmethod
    def _rec(r) -> PacketRecord:
        return PacketRecord(
            r["packet_id"],
            r["owner"],
            r["eval_date"],
            _load(r["result_json"]),
            Path(r["folder"]) if r["folder"] else None,
            r["name"],
            r["owner_label"],
            r["created_at"],
        )

    def get(self, packet_id):
        rows = self.db.run("SELECT * FROM packets WHERE packet_id=?", (packet_id,))
        return self._rec(rows[0]) if rows else None

    def all(self):
        return [self._rec(r) for r in self.db.run("SELECT * FROM packets ORDER BY created_at")]

    def for_owner(self, owner):
        rows = self.db.run("SELECT * FROM packets WHERE owner=? ORDER BY created_at DESC", (owner,))
        return [self._rec(r) for r in rows]


class SqliteDecisionStore:
    def __init__(self, db: Database):
        self.db = db

    def append(self, packet_id, decision, reason, officer):
        now = datetime.now(UTC).isoformat()
        # Append-only: there is no update or delete. seq is computed in the INSERT itself.
        self.db.run(
            "INSERT INTO decisions(packet_id,seq,decision,reason,officer,recorded_at) "
            "SELECT ?, COALESCE(MAX(seq),0)+1, ?, ?, ?, ? FROM decisions WHERE packet_id=?",
            (packet_id, decision, reason, officer, now, packet_id),
        )
        return self.list(packet_id)[-1]

    def list(self, packet_id):
        rows = self.db.run("SELECT * FROM decisions WHERE packet_id=? ORDER BY seq", (packet_id,))
        return [
            Decision(r["seq"], r["decision"], r["reason"], r["officer"], r["recorded_at"])
            for r in rows
        ]


class DocumentIndex:
    """Which stored files belong to which owner and packet; survives restarts."""

    def __init__(self, db: Database):
        self.db = db

    def add(self, packet_id, owner, filename, size, sha256, backend, key):
        self.db.run(
            "INSERT INTO packet_documents VALUES(?,?,?,?,?,?,?,?)",
            (packet_id, owner, filename, size, sha256, backend, key, datetime.now(UTC).isoformat()),
        )

    def names(self, packet_id: str) -> list[str]:
        rows = self.db.run(
            "SELECT filename FROM packet_documents WHERE packet_id=? ORDER BY filename",
            (packet_id,),
        )
        return [r["filename"] for r in rows]
