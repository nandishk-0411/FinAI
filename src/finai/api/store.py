"""In-memory stubs. TODO(security-pass): encrypted, tamper-evident storage (ADR-0008)."""

from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Protocol

from finai.pipeline import PipelineResult


@dataclass
class PacketRecord:
    packet_id: str
    owner: str  # client session label
    eval_date: str
    result: PipelineResult
    folder: Path | None = None  # source files, for the redacted citation snippet
    name: str = ""  # human label; set for seeded fixtures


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
