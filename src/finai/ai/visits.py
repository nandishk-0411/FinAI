"""What earlier, decided applications of the same business found, and the Case Partner that uses it.

- Only a decided case is remembered, once, as the rule checks saw it. The officer's typed reason is
  kept with every unknown word hidden. Searches are scoped to one business in the SQL itself.
- Earlier findings are history. They are shown next to the current evidence, never mixed into it.
- The Case Partner runs in the background worker, once per state of the case, so neither a page nor
  an upload waits for a model.
"""

from __future__ import annotations

import hashlib
import json
import logging
from datetime import UTC, datetime

from finai.agents.case_partner import GENERIC_QS, partner
from finai.ai.wording import label, sentence
from finai.redaction import typed_text

log = logging.getLogger(__name__)
SOURCE = "case_outcome"
OPEN = ("discrepancy_found", "unable_to_read")
OUTCOME = {
    "APPROVE": "Approved",
    "ESCALATE_HARD_FAIL": "Passed on for escalation",
    "ESCALATE": "Passed on for escalation",
    "REJECT": "Rejected",
}


def _open_checks(svc, app_id: str) -> list[dict]:
    rows = svc.db.run("SELECT checks_json FROM ai_case_results WHERE application_id=?", (app_id,))
    checks = json.loads(rows[0]["checks_json"] or "[]") if rows else []
    return [c for c in checks if c["status"] in OPEN]


def remember(
    svc, app_id: str, decision: str, reason: str, corrected: list[dict] | None = None
) -> None:
    """Called once a person has decided. Never raises: a decision must not fail because of memory."""
    try:
        # an escalated case comes back and is decided again: the last outcome is the one to remember
        svc.db.run(
            "DELETE FROM case_memory_chunks WHERE application_id=? AND source_type=?",
            (app_id, SOURCE),
        )
        app = svc.row(app_id)
        body = {
            "outcome": OUTCOME.get(decision, label(decision.lower())),
            "reason": typed_text(reason)[:300],
            "findings": [
                {"kind": c["kind"], "detail": c["detail"]}
                for c in [*_open_checks(svc, app_id), *(corrected or [])]
            ],
        }
        n = len(earlier(svc, app["business_key"], app_id)) + 1
        svc.memory.add(app["business_key"], app_id, f"Visit {n}", SOURCE, json.dumps(body))
    except Exception:  # noqa: BLE001 - the decision is already stored; memory is a convenience
        log.warning("the visit of %s could not be remembered", app_id)


def earlier(svc, business_key: str, app_id: str) -> list[dict]:
    """Decided visits of this business, oldest first, without the case itself."""
    out = []
    for r in svc.db.run(
        "SELECT id, visit_label, sanitized_content, created_at FROM case_memory_chunks WHERE "
        "business_key=? AND source_type=? AND application_id<>? ORDER BY created_at, id",
        (business_key, SOURCE, app_id),
    ):
        try:
            body = json.loads(r["sanitized_content"])
        except ValueError:
            continue
        out.append({"id": r["id"], "visit": r["visit_label"], "at": r["created_at"], **body})
    return out


def comparison(svc, app_id: str) -> dict:
    """This visit beside the earlier ones, by rule. `again` lists kinds of problem seen before."""
    past = earlier(svc, svc.row(app_id)["business_key"], app_id)
    now = {c["kind"]: c["detail"] for c in _open_checks(svc, app_id)}
    again = [
        {"kind": k, "now": now[k], "before": f["detail"], "visit": v["visit"], "memory_id": v["id"]}
        for v in past
        for f in v["findings"]
        if (k := f["kind"]) in now
    ]
    return {"earlier_visits": past, "again": again}


def prepare_partner(svc, app_id: str) -> bool:
    """Questions for the officer's call, from open items and earlier visits. True when it ran."""
    if svc.row(app_id)["status"] == "decided":
        return False
    supported = svc._supported_items(app_id)
    seen = comparison(svc, app_id)
    for a in seen["again"]:
        supported.append(
            {
                "ref": f"{a['visit']}:{a['kind']}",
                "text": f"{a['visit']} also had this kind of problem ({label(a['kind'])}): "
                f"{a['before']}",
                "required": False,
            }
        )
    decider = svc.decider_for(app_id)
    state = json.dumps([supported, decider.name], sort_keys=True)
    key = hashlib.sha256(state.encode()).hexdigest()[:24]
    before = (svc.run_row(app_id) or {}).get("case_partner") or {}
    if before.get("input_key") == key and not str(before.get("decider")).startswith("rules only"):
        return False
    out = partner(
        {"checks": [], "typed": svc.typed_by_people(app_id)}, {"issues": []}, [], decider, supported
    )
    if decider.name == "sample" or out["decider"].startswith("rules only"):
        # without a model the questions are the open items themselves, nothing generic
        out["officer_questions"] = [f"Can you help with this: {s['text']}" for s in supported][:5]
    else:  # only what the model asked: no stock questions under its name
        out["officer_questions"] = [q for q in out["officer_questions"] if q not in GENERIC_QS]
    svc._save_run(
        app_id,
        case_partner={**out, "input_key": key, "prepared_at": datetime.now(UTC).isoformat()},
    )
    svc.audit.append(None, "system", "case_partner.prepared", app_id, {"by": out["decider"][:120]})
    return True


def view(svc, app_id: str) -> dict:
    """For the officer workspace: docs/api-agentic-views.md, `case_partner`."""
    cp = (svc.run_row(app_id) or {}).get("case_partner") or {}
    by = str(cp.get("decider") or "")
    mode = (
        "not_run"
        if not cp
        else "deterministic"
        if by.startswith("rules only")
        else "sample"
        if by.startswith("sample")
        else "model"
    )
    seen = comparison(svc, app_id)
    return {
        "mode": mode,
        "written_by": by or None,
        "prepared_at": cp.get("prepared_at"),
        "officer_questions": cp.get("officer_questions", []),
        "earlier_visits": [
            {
                "visit": v["visit"],
                "at": v["at"],
                "outcome": v["outcome"],
                "reason": v["reason"],
                "findings": [sentence(f["detail"]) for f in v["findings"]],
            }
            for v in seen["earlier_visits"]
        ],
        "seen_before": [
            {"topic": sentence(label(a["kind"])), **{k: a[k] for k in ("now", "before", "visit")}}
            for a in seen["again"]
        ],
        "note": "Questions to ask, not a decision. Earlier visits are history, not current evidence.",
    }
