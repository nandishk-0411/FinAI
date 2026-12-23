"""Fair explanations: prepared by the worker from the current checks, cited, and safe without a model."""

import json

import pytest
from tests.agentic.conftest import make_worker, new_case
from tests.agentic.test_backend_gaps import (
    INV_BAD,
    INV_GOOD,
    case_with_invoice,
    pdf,
    replace,
    workspace,
)
from tests.agentic.test_visits import escalate
from tests.ai.conftest import upload

from finai.agents.decision import TransportDecisionClient
from finai.ai import explanations


class Model:
    name, model, external, mode = "gemini", "m", True, "live"

    def __init__(self, cite=None, text="A digit may have been read wrongly."):
        self.sent, self.cite, self.text = [], cite, text

    def complete(self, system, user, max_tokens):
        self.sent.append(user)
        asked = json.loads(user)
        if "issues" not in asked:
            return "not json"
        say = {"text": self.text, "citations": [self.cite or asked["refs"][0]]}
        rows = [
            {
                "issue_id": i["issue_id"],
                "worrying": say,
                "everyday": [say, say],
                "settlement_document": "The printed invoice.",
            }
            for i in asked["issues"]
        ]
        return json.dumps({"issues": rows, "priority": []})

    def explained(self):
        return [s for s in self.sent if "issues" in json.loads(s)]


def stored(world, aid):
    return (world.svc.run_row(aid) or {}).get("investigator")


def math_issue(world, aid):
    return next(i for i in stored(world, aid)["issues"] if i["kind"] == "invoice_math")


def test_the_worker_prepares_cited_explanations_without_being_asked(world):
    aid = new_case(world)
    upload(world, aid, "bill.pdf", pdf(INV_BAD))
    make_worker(world).drain()  # and nothing else: no page and no person starts it
    i = math_issue(world, aid)
    assert "1500" in i["summary"] and len(i["everyday"]) == 2 and i["settlement_document"]
    known = {e["evidence_id"] for e in workspace(world, aid)["evidence_references"]}
    for part in (i, i["worrying"], *i["everyday"]):
        assert part["citations"] and set(part["citations"]) <= known
    assert stored(world, aid)["decider"] == "sample" and stored(world, aid)["can_approve"] is False


def test_a_clean_invoice_needs_no_explanation_of_its_total(world):
    aid, _ = case_with_invoice(world, INV_GOOD)
    assert not [i for i in stored(world, aid)["issues"] if i["kind"] == "invoice_math"]


def test_the_model_sees_only_rule_sentences_and_is_asked_once(world):
    m = Model()
    world.svc.live_decider = TransportDecisionClient(m)
    aid, doc = case_with_invoice(world, INV_BAD)
    assert "digit may have been read" in math_issue(world, aid)["worrying"]["text"]
    assert m.explained()
    for sent in m.explained():
        for private in (doc["id"], ".pdf", *INV_BAD):
            assert private not in sent
    n = len(m.explained())
    assert explanations.prepare(world.svc, aid) is False and len(m.explained()) == n


@pytest.mark.parametrize(
    "model", [Model(cite="C-99"), Model(text="This case is approved."), Model(text="")]
)
def test_an_invented_or_unsafe_answer_is_replaced_by_the_rules(world, model):
    world.svc.live_decider = TransportDecisionClient(model)
    aid, _ = case_with_invoice(world, INV_BAD)
    assert stored(world, aid)["decider"].startswith("rules only")
    assert "approved" not in json.dumps(stored(world, aid)["issues"]).lower()
    assert math_issue(world, aid)["worrying"]["text"]


def test_a_case_stopped_by_the_privacy_gate_is_explained_without_a_model(world):
    aid, _ = case_with_invoice(world, INV_BAD)
    world.svc.db.run(
        "UPDATE ai_case_results SET privacy_blocked=? WHERE application_id=?", (True, aid)
    )
    m = Model()
    world.svc.live_decider = TransportDecisionClient(m)
    assert explanations.prepare(world.svc, aid) is True
    assert not m.sent and math_issue(world, aid)


def test_old_explanations_never_describe_new_evidence(world, monkeypatch):
    aid, _ = case_with_invoice(world, INV_BAD)
    real = explanations.investigate

    def slow(facts, decider):  # the file is replaced while the explanation is being written
        world.svc.db.run(
            "UPDATE ai_case_results SET status='stale_replaced' WHERE application_id=?", (aid,)
        )
        return real(facts, decider)

    world.svc._save_run(aid, investigator=None)
    monkeypatch.setattr(explanations, "investigate", slow)
    assert explanations.prepare(world.svc, aid) is False and stored(world, aid) is None


def test_replacing_the_file_replaces_its_explanations(world):
    aid, doc = case_with_invoice(world, INV_BAD)
    r = replace(world, aid, doc["id"], "bill2.pdf", pdf(INV_GOOD))
    assert r.status_code in (200, 201), r.text
    assert stored(world, aid) is None  # nothing old is shown meanwhile
    make_worker(world).drain()
    assert not [i for i in stored(world, aid)["issues"] if i["kind"] == "invoice_math"]


def test_a_decided_case_keeps_its_explanations(world):
    aid, _ = case_with_invoice(world, INV_BAD)
    escalate(world, aid)
    before = stored(world, aid)
    assert before and explanations.prepare(world.svc, aid) is False and stored(world, aid) == before


def test_owners_never_receive_explanations(world):
    aid, _ = case_with_invoice(world, INV_BAD)
    for path in (f"owner/applications/{aid}/overview", f"applications/{aid}"):
        t = world.get(f"/api/{path}", headers=world.owner).text
        assert "worrying" not in t and "may have been raised" not in t, path


def test_a_failure_never_stops_the_case(world, monkeypatch):
    monkeypatch.setattr(explanations, "prepare", lambda *a, **k: 1 / 0)
    aid = new_case(world)
    upload(world, aid, "bill.pdf", pdf(INV_BAD))
    make_worker(world).drain()
    assert workspace(world, aid)["checks"]


def test_the_owner_can_tell_updates_from_answers(world):
    aid, _ = case_with_invoice(world, INV_BAD)
    world.post(
        f"/api/applications/{aid}/chat",
        headers=world.owner,
        json={"message": "What is the status?"},
    )
    log = [
        m
        for m in world.get(f"/api/applications/{aid}/chat", headers=world.owner).json()
        if m["sender_role"] == "assistant"
    ]
    assert {m["automatic"] for m in log} == {True, False} and log[-1]["automatic"] is False


def test_the_model_never_accuses_anyone(world):
    world.svc.live_decider = TransportDecisionClient(Model(text="This shows fraudulent billing."))
    aid, _ = case_with_invoice(world, INV_BAD)
    assert "accused" in stored(world, aid)["decider"]
    assert "fraud" not in json.dumps(stored(world, aid)["issues"]).lower()


def test_internal_check_ids_are_not_shown(world):
    m = Model(text="The supplier made a typo in the total based on C-03.")
    world.svc.live_decider = TransportDecisionClient(m)
    aid, _ = case_with_invoice(world, INV_BAD)
    assert math_issue(world, aid)["worrying"]["text"] == "The supplier made a typo in the total."
