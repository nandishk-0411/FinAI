"""AI #2, the Investigator: turns the Smart Checker's failures into typed flags and, for each
problem, ONE worrying and TWO everyday explanations, each cited, plus the exact document that
would settle it. It cannot change a check result or approve anything; its output is dropped
(not trimmed) if a citation is invented or it uses approval language."""

from pydantic import BaseModel, TypeAdapter, ValidationError, field_validator

from finai.agent3.gate import APPROVAL
from finai.agents.decision import (
    OUTCOME_LANGUAGE,
    DecisionClient,
    DecisionError,
    Flag,
    SampleDecisionClient,
    task_backend,
)
from finai.agents.reply_assistant import PROMISE

_FLAGS = TypeAdapter(list[Flag])


class Explanation(BaseModel):
    text: str
    citations: list[str]


class Issue(BaseModel):
    issue_id: str
    kind: str
    summary: str
    citations: list[str]
    worrying: Explanation
    everyday: list[Explanation]
    settlement_document: str

    @field_validator("everyday")
    @classmethod
    def _two(cls, v):
        if len(v) != 2:
            raise ValueError("exactly two everyday explanations")
        return v


def investigate(facts: dict, decider: DecisionClient) -> dict:
    """`facts` is the masked output of `build_facts`, fetched through the MCP gateway."""
    note = None
    try:
        raw = decider.complete("investigate", facts)
    except DecisionError as e:
        raw, note = SampleDecisionClient().complete("investigate", facts), f"fallback: {e}"
    if raw.get("no_model_call") and decider.name != "sample":
        note = "no model call was needed"
    valid = set(facts["refs"])
    try:
        flags = _FLAGS.validate_python(raw.get("flags", []))
    except ValidationError:
        flags = []
    issues, rejected = [], []
    for r in raw.get("issues", []):
        try:
            i = Issue.model_validate(r)
        except ValidationError:
            rejected.append({"issue": str(r.get("issue_id", "?")), "why": "SHAPE"})
            continue
        cites = [*i.citations, *i.worrying.citations, *(c for e in i.everyday for c in e.citations)]
        text = " ".join([i.summary, i.worrying.text, *(e.text for e in i.everyday)])
        if (
            not i.worrying.citations
            or any(not e.citations for e in i.everyday)
            or any(c not in valid for c in cites)
        ):
            rejected.append({"issue": i.issue_id, "why": "UNCITED_OR_INVALID_CITATION"})
        elif APPROVAL.search(text) or PROMISE.search(text) or OUTCOME_LANGUAGE.search(text):
            rejected.append({"issue": i.issue_id, "why": "APPROVAL_LANGUAGE"})
        else:
            issues.append(i.model_dump())
    return {
        "decider": f"rules only, not AI-written ({note})"
        if note
        else task_backend(decider, "investigate"),
        "flags": [f.model_dump() for f in flags],
        "issues": issues,
        "rejected": rejected,
        "can_approve": False,
    }
