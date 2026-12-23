"""Cross-visit memory and the Case Partner inside the document pipeline."""

import json

from tests.agentic.conftest import make_worker, new_case, uid
from tests.agentic.test_backend_gaps import (
    INV_BAD,
    INV_GOOD,
    case_with_invoice,
    decide,
    pdf,
    workspace,
)
from tests.ai.agentic import assign, decision_body
from tests.ai.conftest import upload

from finai.agents.case_partner import GENERIC_QS
from finai.agents.decision import TransportDecisionClient
from finai.ai import copilot, visits


def escalate(world, aid, reason="The total is wrong; Kamala Example could not explain it."):
    h = (
        world.officer
        if world.svc.row(aid)["assigned_officer_id"] == uid(world, "off@example.com")
        else world.officer2
    )
    body = decision_body(world, aid, h, "ESCALATE_HARD_FAIL", reason)
    r = world.post(f"/api/officer/applications/{aid}/decision", headers=h, json=body)
    assert r.status_code == 200, r.text


def second_visit(world, lines=INV_BAD, headers=None):
    aid = new_case(world, headers)
    upload(world, aid, "bill.pdf", pdf([*lines, "Remarks: second"]), headers=headers)
    make_worker(world).drain()
    return aid


class Spy:
    name, model, external, mode = "gemini", "m", True, "live"

    def __init__(self):
        self.sent = []

    def complete(self, system, user, max_tokens):
        self.sent.append(user)
        items = json.loads(user).get("supported") or []
        return json.dumps(
            {
                "officer_questions": [
                    {"ref": i["ref"], "question": f"Could you explain item {n + 1}?"}
                    for n, i in enumerate(items[:3])
                ]
            }
        )


def test_a_decided_visit_is_remembered_once_without_names(world):
    aid, _ = case_with_invoice(world, INV_BAD)
    assert visits.view(world.svc, aid)["earlier_visits"] == []
    escalate(world, aid)
    visits.remember(world.svc, aid, "APPROVE", "again")
    rows = world.svc.db.run("SELECT * FROM case_memory_chunks WHERE source_type='case_outcome'")
    assert len(rows) == 1 and "1500" in rows[0]["sanitized_content"]
    assert "Kamala" not in rows[0]["sanitized_content"]


def test_the_next_visit_shows_the_same_problem_beside_the_current_one(world):
    first, _ = case_with_invoice(world, INV_BAD)
    escalate(world, first)
    aid = second_visit(world)
    cp = workspace(world, aid)["case_partner"]
    assert [v["visit"] for v in cp["earlier_visits"]] == ["Visit 1"]
    assert cp["earlier_visits"][0]["outcome"] == "Passed on for escalation"
    assert any("1500" in s["before"] and s["visit"] == "Visit 1" for s in cp["seen_before"])
    assert cp["mode"] == "sample" and any("Visit 1" in q for q in cp["officer_questions"])
    # history never counts as a current finding
    assert not any("Visit 1" in c["detail"] for c in workspace(world, aid)["checks"])


def test_a_problem_that_is_gone_is_not_reported_as_seen_again(world):
    first, _ = case_with_invoice(world, INV_BAD)
    escalate(world, first)
    aid = second_visit(world, INV_GOOD)
    seen = workspace(world, aid)["case_partner"]["seen_before"]
    assert not any("quantity" in s["now"].lower() for s in seen)


def test_another_business_never_sees_the_visit(world):
    first, _ = case_with_invoice(world, INV_BAD)
    escalate(world, first)
    other = second_visit(world, headers=world.owner2)  # same business name, another owner
    cp = workspace(world, other)["case_partner"]
    assert cp["earlier_visits"] == [] and cp["seen_before"] == []


def test_owners_never_receive_the_partner_or_the_visits(world):
    first, _ = case_with_invoice(world, INV_BAD)
    escalate(world, first)
    aid = second_visit(world)
    for path in ("overview", "summary", "report"):
        t = world.get(f"/api/owner/applications/{aid}/{path}", headers=world.owner).text
        assert "case_partner" not in t and "Visit 1" not in t, path


def test_the_partner_asks_the_model_once_per_state_and_only_about_open_items(world):
    spy = Spy()
    world.svc.live_decider = TransportDecisionClient(spy)
    aid, _ = case_with_invoice(world, INV_BAD)
    asked = [s for s in spy.sent if "supported" in s]
    assert asked and "1500" in asked[-1]
    n = len(asked)
    assert visits.prepare_partner(world.svc, aid) is False  # nothing changed: no second call
    assert len([s for s in spy.sent if "supported" in s]) == n
    cp = visits.view(world.svc, aid)
    assert not set(cp["officer_questions"]) & set(GENERIC_QS)
    assert cp["mode"] == "model" and "Could you explain item 1?" in cp["officer_questions"]


def test_without_the_model_the_open_items_are_the_questions(world):
    spy = Spy()
    spy.complete = lambda *a: "not json"
    world.svc.live_decider = TransportDecisionClient(spy)
    aid, _ = case_with_invoice(world, INV_BAD)
    cp = visits.view(world.svc, aid)
    assert cp["mode"] == "deterministic" and "1500" in " ".join(cp["officer_questions"])


def test_the_copilot_can_answer_about_earlier_visits(world):
    first, _ = case_with_invoice(world, INV_BAD)
    escalate(world, first)
    aid = second_visit(world)
    assign(world, aid, world.officer)
    r = world.post(
        f"/api/officer/cases/{aid}/copilot",
        headers=world.officer,
        json={"message": "What did an earlier visit find?"},
    ).json()
    assert "Visit 1" in r["answer"] and "1500" in r["answer"]
    assert "case_memory_chunks" in r["record_sources"]
    assert "list_earlier_visits" in copilot.TOOL_ARGS


def test_decide_still_works_when_memory_cannot_be_written(world, monkeypatch):
    aid, _ = case_with_invoice(world, INV_GOOD)
    monkeypatch.setattr(
        world.svc.memory,
        "add",
        lambda *a: (_ for _ in ()).throw(RuntimeError("database is locked")),
    )
    assert decide(world, aid).status_code == 200
