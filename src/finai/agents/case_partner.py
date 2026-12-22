"""AI #3, the Case Partner: compares this visit with earlier ones using RAG over masked case
memory (already scoped to one business by the caller), notices shifting explanations, balances
strengths against concerns, drafts 3 to 5 call questions for the officer and a plain-English
checklist for the owner. The owner checklist passes the same client-safety gate as Agent 3's."""

from pydantic import BaseModel, ValidationError

from finai.agent3.gate import APPROVAL, client_safe
from finai.agent3.llm import GENERIC_ITEM
from finai.agents.decision import (
    OUTCOME_LANGUAGE,
    DecisionClient,
    DecisionError,
    SampleDecisionClient,
    task_backend,
)
from finai.agents.reply_assistant import PROMISE

GENERIC_QS = [
    "What changed in the business since we last spoke?",
    "Can you talk me through your last three months of sales?",
    "Who handles day-to-day paperwork, and who signs for the firm?",
]


class PartnerOut(BaseModel):
    visit_comparison: list[dict]
    shifting_explanations: list[str]
    strengths: list[str]
    concerns: list[str]
    officer_questions: list[str]
    owner_checklist: list[str]


def partner(base: dict, investigator: dict, memory: list[dict], decider: DecisionClient) -> dict:
    facts = {**base, "issues": investigator["issues"], "memory": memory}
    note = None
    try:
        raw = decider.complete("partner", facts)
    except DecisionError as e:
        raw, note = SampleDecisionClient().complete("partner", facts), f"fallback: {e}"
    try:
        out = PartnerOut.model_validate(raw)
    except ValidationError:
        out = PartnerOut.model_validate(SampleDecisionClient().complete("partner", facts))
        note = "fallback: invalid model output"
    qs = [
        q
        for q in out.officer_questions
        if q.strip() and not (APPROVAL.search(q) or PROMISE.search(q) or OUTCOME_LANGUAGE.search(q))
    ][:5]
    for g in GENERIC_QS:
        if len(qs) >= 3:
            break
        qs.append(g)
    checklist = [
        t
        if client_safe(t) and not PROMISE.search(t) and not OUTCOME_LANGUAGE.search(t)
        else GENERIC_ITEM
        for t in out.owner_checklist
    ]
    return {
        **out.model_dump(),
        "officer_questions": qs,
        "owner_checklist": list(dict.fromkeys(checklist)),
        "decider": f"rules only, not AI-written ({note})"
        if note
        else task_backend(decider, "partner"),
        "memory_chunks_used": len(memory),
    }
