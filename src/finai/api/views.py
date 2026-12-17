"""The client/officer split. The client view is a closed model: it cannot carry anything else."""

from typing import Literal

from pydantic import BaseModel, ConfigDict

from finai.api.store import Decision, PacketRecord
from finai.config import DEMO_BANNER


class Step(BaseModel):
    model_config = ConfigDict(extra="forbid")
    step: str
    done: bool


class ClientView(BaseModel):
    model_config = ConfigDict(extra="forbid")
    packet_id: str
    status: Literal["UNDER_REVIEW", "ACTION_NEEDED", "APPROVED"]
    tracker: list[Step]
    message: str
    actions: list[str]
    banner: str = DEMO_BANNER
    created_at: str = ""
    files: list[str] = []


def client_view(
    rec: PacketRecord, decisions: list[Decision], files: list[str] | None = None
) -> ClientView:
    brief = rec.result.brief
    last = decisions[-1].decision if decisions else None
    actions = [i.text for i in brief.client_checklist.items]
    if last == "APPROVE":
        status = "APPROVED"
    elif last == "REQUEST_RESCAN" or (actions and last is None):
        status = "ACTION_NEEDED"
    else:
        status = "UNDER_REVIEW"
    return ClientView(
        packet_id=rec.packet_id,
        status=status,
        tracker=[
            Step(step="Documents received", done=True),
            Step(step="Automatic checks finished", done=True),
            Step(step="Branch officer review", done=last is not None),
            Step(step="Decision shared with you", done=status == "APPROVED"),
        ],
        message=brief.client_checklist.message,
        actions=actions,
        created_at=rec.created_at,
        files=files or [],
    )


def officer_summary(rec: PacketRecord, decisions: list[Decision]) -> dict:
    return {
        "packet_id": rec.packet_id,
        "name": rec.name or rec.packet_id,
        "owner": rec.owner_label or rec.owner,
        "overall": rec.result.brief.overall,
        "packet_status": rec.result.packet.status,
        "latest_decision": decisions[-1].decision if decisions else None,
    }


def officer_view(rec: PacketRecord, decisions: list[Decision]) -> dict:
    p = rec.result.packet
    return {
        **officer_summary(rec, decisions),
        "evaluation_date": rec.eval_date,
        "pii_log": p.redaction_log.model_dump(),  # counts and locations, never values
        "documents": [d.model_dump() for d in p.documents],  # cited fields
        "skipped_files": [s.model_dump() for s in p.skipped_files],
        "ledger": rec.result.ledger.model_dump(),
        "case_brief": rec.result.brief.model_dump(),
        "decisions": [d.__dict__ for d in decisions],
    }
