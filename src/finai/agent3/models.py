"""case_brief.json. Officer-side only: the client view is built from a narrow subset (api/views)."""

from typing import Literal

from pydantic import model_validator

from finai.agent1.schema import Citation
from finai.agent2.ledger import Status, Strict


class ReconFinding(Strict):
    id: str  # continues the ledger's F-xxx numbering
    rule_id: str
    status: Literal["PASS", "SOFT_FLAG"]
    message: str
    citations: list[Citation]
    details: dict[str, str]


class BriefClaim(Strict):
    text: str
    refs: list[str]  # finding ids
    citations: list[Citation]


class FlaggedClaim(Strict):
    audience: Literal["officer", "client"]
    text: str
    reason: str


class ClientChecklist(Strict):
    message: str
    items: list[BriefClaim]


class CaseBrief(Strict):
    schema_version: Literal["1.0"] = "1.0"
    packet_id: str
    overall: Status  # never better than the ledger's
    packet_status: Literal["COMPLETE", "NEEDS_ATTENTION"]
    applicant_approved: Literal[False] = False  # Agent 3 can never approve; only a human can
    hard_fail_ids: list[str]  # ledger HARD_FAILs, carried verbatim and locked
    reconciliation: list[ReconFinding]
    officer_brief: list[BriefClaim]
    client_checklist: ClientChecklist
    flagged_claims: list[FlaggedClaim]

    @model_validator(mode="after")
    def _hard_fail_is_locked(self):
        if self.hard_fail_ids and self.overall != "HARD_FAIL":
            raise ValueError("a HARD_FAIL cannot be lowered")
        return self
