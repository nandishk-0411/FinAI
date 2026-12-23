"""Fair explanations for the officer: for each open finding of the CURRENT checks, one worrying and
two everyday readings, each cited, and the paper that would settle it.

- The worker prepares them after its checks, once per state of the case, so no page waits for a model.
- The findings come from the rule checks. A model may only reword the explanations of findings that
  exist; its answer is dropped, not trimmed, when it cites or claims anything else (`investigate`).
- A model sees rule-written sentences and check ids: no document text, no filename, no evidence id.
- When the privacy gate stopped the case, or no model may be used, the built-in explanations are
  stored and labelled as such.
"""

from __future__ import annotations

import hashlib
import json
import re
from datetime import UTC, datetime

from finai.agents.decision import SampleDecisionClient
from finai.agents.investigator import investigate

# check kind -> explanation. A missing paper or an unconfirmed format is not a contradiction: those
# are listed as missing evidence instead.
EXPLAINED = {
    "invoice_math": "invoice_math",
    "table_total": "totals",
    "planted_instructions": "text written to steer a computer",
    "balance_sheet": "totals",
    "gstin_checksum": "gstin",
    "gstin_pan_match": "pan",
    "pan_consistency": "pan",
    "licence_expiry": "expiry",
    "date_plausible": "future_date",
    "business_name_consistency": "name",
    "address_consistency": "address",
    "duplicate_document": "duplicate",
    "readability": "unreadable",
    "required_field": "unreadable",
    "date_readable": "unreadable",
}
# "Worrying" is about the paper. An accusation of a person or business is never shown.
ACCUSES = re.compile(
    r"\b(?:fraud\w*|crim\w*|launder\w*|forg(?:ed|ery|ing)|fak(?:e|ed|ing)|scam\w*|cheat\w*|"
    r"deliberate\w*|intentional\w*|dishonest\w*|illegal\w*)\b",
    re.I,
)
_CHECK_ID = re.compile(
    r"\s*(?:\b(?:based on|in|for|from|see|per)\s+)?(?:the\s+)?(?:check\s+)?\bC-\d+\b", re.I
)
_STATUS = {"discrepancy_found": "HARD_FAIL", "unable_to_read": "SOFT_FLAG"}


def _current(svc, app_id: str) -> tuple[list[dict], bool] | None:
    """The stored open findings and whether privacy blocked the case. None: nothing current."""
    rows = svc.db.run(
        "SELECT checks_json, status, privacy_blocked FROM ai_case_results WHERE application_id=?",
        (app_id,),
    )
    if not rows or not rows[0]["checks_json"] or rows[0]["status"] == "stale_replaced":
        return None
    found = [
        c
        for c in json.loads(rows[0]["checks_json"])
        if c["status"] in _STATUS and c["kind"] in EXPLAINED
    ]
    return found, bool(rows[0]["privacy_blocked"])


def prepare(svc, app_id: str, *, rules_only: bool = False) -> bool:
    """True when explanations were written. `rules_only` never calls a model (used in a request)."""
    if svc.row(app_id)["status"] == "decided" or (now := _current(svc, app_id)) is None:
        return False
    found, blocked = now
    decider = SampleDecisionClient() if rules_only or blocked else svc.decider
    facts = {
        "checks": [
            {
                "id": c["id"],
                "kind": EXPLAINED[c["kind"]],
                "status": _STATUS[c["status"]],
                "detail": c["detail"],
            }
            for c in found
        ],
        "fields": {},
        "clauses": [],
        "refs": [c["id"] for c in found],
    }
    state = json.dumps([found, decider.name, blocked], sort_keys=True)
    key = hashlib.sha256(state.encode()).hexdigest()[:24]
    before = (svc.run_row(app_id) or {}).get("investigator") or {}
    if before.get("input_key") == key and "fallback" not in str(before.get("decider")):
        return False
    out = investigate(facts, decider)
    prose = [t for i in out["issues"] for t in (i["worrying"], *i["everyday"])]
    if any(ACCUSES.search(t["text"]) for t in prose):
        out = investigate(facts, SampleDecisionClient())
        out["decider"] = "rules only, not AI-written (the model's wording accused someone)"
    if _current(svc, app_id) != now:
        return False  # the evidence changed while this was written; its own job writes again
    evidence = {c["id"]: c["evidence_ids"] or [c["id"]] for c in found}

    def real(ids: list[str]) -> list[str]:
        return list(dict.fromkeys(e for i in ids for e in evidence[i]))

    for i in out["issues"]:
        for part in (i, i["worrying"], *i["everyday"]):
            part["citations"] = real(part["citations"])
            if "text" in part:  # our own check ids mean nothing to a reader
                part["text"] = _CHECK_ID.sub("", part["text"])
    svc._save_run(
        app_id,
        investigator={**out, "input_key": key, "prepared_at": datetime.now(UTC).isoformat()},
    )
    svc.audit.append(None, "system", "explanations.prepared", app_id, {"by": out["decider"][:120]})
    return True
