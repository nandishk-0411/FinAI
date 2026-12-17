"""verification_ledger.json: the only place a pass or mismatch is decided (ADR-0003)."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, model_validator

from finai.agent1.schema import Citation

Status = Literal["PASS", "SOFT_FLAG", "UNVERIFIED_TIMEOUT", "MISSING_OR_UNVERIFIED", "HARD_FAIL"]
RANK = {
    s: i
    for i, s in enumerate(
        ("PASS", "SOFT_FLAG", "UNVERIFIED_TIMEOUT", "MISSING_OR_UNVERIFIED", "HARD_FAIL")
    )
}  # noqa: E501


def worst(statuses) -> Status:
    return max(statuses, key=RANK.__getitem__, default="PASS")


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Finding(Strict):
    id: str  # F-001, F-002, ... in generation order
    rule_id: str
    status: Status
    message: str
    citations: list[Citation]  # carried forward from Agent 1; empty for packet-level findings
    details: dict[str, str]


class Ledger(Strict):
    schema_version: Literal["1.0"] = "1.0"
    packet_id: str
    evaluation_date: str  # injected, never read from the clock
    packet_status: Literal["COMPLETE", "NEEDS_ATTENTION"]
    overall: Status
    findings: list[Finding]

    @model_validator(mode="after")
    def _overall_is_worst(self):
        if self.overall != worst(f.status for f in self.findings):
            raise ValueError("overall must be the worst finding status")
        return self
