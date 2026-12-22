"""AI #4, the Reply Assistant: grounded two-sided chat.

Owner side answers only from the owner's own masked file: no scores, no fraud words, no internal
rule names (the client-safety gate), never a promise of approval. Officer side gives cited Q&A
and drafts a reply that is stored as a draft; only the officer's Send makes it visible."""

import re

from finai.agent3.gate import APPROVAL, client_safe
from finai.agents.decision import DecisionClient, DecisionError

OWNER_FALLBACK = (
    "I can only answer from your own file. You can ask what is still needed, or press "
    "Escalate to send your question to your branch officer."
)
PROMISE = re.compile(
    r"\b(will be|is going to be|you(?:'|\u2019)ll be|you will be)\s+(approved|cleared|accepted)",
    re.I,
)
STATUS_TEXT = {
    "draft": "being prepared",
    "submitted": "submitted and with the branch team",
    "in_review": "being reviewed by the branch team",
    "needs_info": "waiting for a few more documents",
    "decided": "decided; your officer will contact you",
}


UNAVAILABLE = (
    "The AI assistant is unavailable right now, so this is not an AI answer. Nothing about your "
    "file has changed. Please try again shortly, or ask your KYC officer.",
    "The AI assistant is unavailable right now, so no answer was generated. Please try again.",
)


def reply(audience: str, question: str, ctx: dict, decider: DecisionClient) -> dict:
    inv = ctx.get("investigator") or {"issues": []}
    issues = inv["issues"]
    facts = {
        "audience": audience,
        "question": question[:1000],
        "checklist": (ctx.get("case_partner") or {}).get("owner_checklist", []),
        "issues": issues if audience == "officer" else [],  # the owner side never sees internals
        "memory": ctx.get("memory", []) if audience == "officer" else [],
        "typed": ctx.get("typed", []),  # sentences people wrote, hidden from a model
        "refs": [c["id"] for c in (ctx.get("smart") or {}).get("checks", [])],
        "status_text": ctx.get("status_text")
        or STATUS_TEXT.get(ctx.get("status", ""), "with the branch team"),
    }
    try:
        raw = decider.complete("reply", facts)
    except DecisionError as e:
        # no stand-in answer: the person is told plainly that no AI answered them
        return {
            "text": UNAVAILABLE[audience == "officer"],
            "citations": [],
            "decider": f"unavailable ({e})",
        }
    text = str(raw.get("text", "")).strip()[:2000]
    valid = set(facts["refs"]) | {c for i in issues for c in i["citations"]}
    cites = [c for c in raw.get("citations", []) if c in valid] if audience == "officer" else []
    if audience == "owner":
        if (
            not text
            or not client_safe(text)
            or PROMISE.search(text)
            or re.search(r"\b\d+(\.\d+)?\s*/\s*\d+|score|severity", text, re.I)
        ):
            text = OWNER_FALLBACK
    elif APPROVAL.search(text) or PROMISE.search(text):
        text = "[Withheld: draft contained approval language. Decisions are the officer's alone.]"
    return {
        "text": text,
        "citations": cites,
        "decider": decider.name,
    }
