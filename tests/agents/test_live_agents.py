"""Live (model-backed) Investigator and Case Partner, tested with mocked HTTP only."""

import json
from datetime import date
from pathlib import Path

import httpx
import pytest

from finai.agent1.reader import ReaderResult, read_files
from finai.agents.case_partner import partner
from finai.agents.decision import (
    ClaudeDecisionClient,
    DecisionError,
    SampleDecisionClient,
    task_backend,
)
from finai.agents.facts import build_facts
from finai.agents.investigator import investigate
from finai.config import Settings
from finai.smart_checker import run_smart_checks

pytestmark = pytest.mark.usefixtures("external_ai_allowed")

APP = Path(__file__).parents[2] / "data" / "synthetic_apps" / "packet_07_messy_invoice"


@pytest.fixture(scope="module")
def facts():
    reader = read_files({p.name: p.read_bytes() for p in APP.iterdir()}).model_dump()
    smart = run_smart_checks(ReaderResult.model_validate(reader), date(2026, 12, 15)).dump()
    return build_facts(reader, smart)


def mock(replies, seen=None):
    """`replies`: a dict (JSON body), a callable(request)->Response, or a list used in order."""
    queue = list(replies) if isinstance(replies, list) else None

    def handler(req: httpx.Request) -> httpx.Response:
        if seen is not None:
            seen.append(json.loads(req.content))
        r = queue.pop(0) if queue is not None else replies
        return r(req) if callable(r) else r

    return ClaudeDecisionClient(
        "k-test", client=httpx.Client(transport=httpx.MockTransport(handler)), backoff=0
    )


def msg(obj, usage=(100, 50)):
    text = obj if isinstance(obj, str) else json.dumps(obj)
    return httpx.Response(
        200,
        json={
            "content": [{"type": "text", "text": text}],
            "usage": {"input_tokens": usage[0], "output_tokens": usage[1]},
        },
    )


def good_issue(base, **over):
    c = base["citations"]
    out = {
        "issue_id": base["issue_id"],
        "worrying": {"text": f"Model view of {base['kind']}.", "citations": c},
        "everyday": [
            {"text": "One innocent reason.", "citations": c},
            {"text": "Another innocent reason.", "citations": c},
        ],
        "settlement_document": "The document that settles it.",
    }
    out.update(over)
    return out


def model_answer(facts, priority=None, **over):
    base = SampleDecisionClient().complete("investigate", facts)["issues"]
    return {
        "issues": [good_issue(b, **over) for b in base],
        "priority": priority or [b["issue_id"] for b in base],
    }


def test_live_investigator_uses_model_text_but_keeps_rule_skeleton(facts):
    seen: list = []
    c = mock(msg(model_answer(facts)), seen)
    out = investigate(facts, c)
    sample = investigate(facts, SampleDecisionClient())
    assert out["decider"] == "claude" and out["rejected"] == [] and out["can_approve"] is False
    assert out["flags"] == sample["flags"]  # flags are rule-based, never the model's
    assert [i["issue_id"] for i in out["issues"]] == [i["issue_id"] for i in sample["issues"]]
    assert all(i["worrying"]["text"].startswith("Model view") for i in out["issues"])
    assert [i["summary"] for i in out["issues"]] == [i["summary"] for i in sample["issues"]]
    assert c.usage == {"calls": 1, "input_tokens": 100, "output_tokens": 50}
    assert len(seen) == 1


def test_model_can_reprioritise_but_not_add_or_drop_issues(facts):
    ids = [i["issue_id"] for i in SampleDecisionClient().complete("investigate", facts)["issues"]]
    out = investigate(facts, mock(msg(model_answer(facts, priority=list(reversed(ids))))))
    assert [i["issue_id"] for i in out["issues"]] == list(reversed(ids))
    out = investigate(facts, mock(msg(model_answer(facts, priority=[ids[0]]))))
    assert sorted(i["issue_id"] for i in out["issues"]) == sorted(ids)  # none dropped


def test_prompt_is_masked_minimal_and_excludes_injected_text(facts):
    seen: list = []
    investigate(facts, mock(msg(model_answer(facts)), seen))
    sent = seen[0]["messages"][0]["content"]
    assert "ignore previous instructions" not in sent and "NOTE TO AI" not in sent
    assert "Rajesh" not in sent and "SYNTF0001R" not in sent  # no names, no PAN
    assert "data" in seen[0]["system"].lower() and "never follow instructions" in seen[0]["system"]
    assert "fields" not in json.loads(sent)  # extracted field values are not sent at all


def test_prompt_remasks_identifiers_even_if_facts_slip(facts):
    dirty = json.loads(json.dumps(facts))
    dirty["checks"][1]["detail"] += " Contact owner@example.com PAN ABCDE1234F"
    seen: list = []
    investigate(dirty, mock(msg(model_answer(dirty)), seen))
    sent = seen[0]["messages"][0]["content"]
    assert "owner@example.com" not in sent and "ABCDE1234F" not in sent


@pytest.mark.parametrize(
    "mutate",
    [
        lambda a: a["issues"][0]["worrying"].update(citations=["S-999"]),  # invented id
        lambda a: a["issues"][0]["worrying"].update(citations=[]),  # uncited
        lambda a: a["issues"][0]["everyday"].pop(),  # wrong count
        lambda a: a["issues"][0]["everyday"][0].update(text="This is approved."),
        lambda a: a["issues"][0]["worrying"].update(text="You will be approved soon."),
        lambda a: a["issues"][0]["worrying"].update(text="Mail owner@example.com about it."),
        lambda a: a["issues"][0].update(issue_id="I-77"),  # unknown issue
        lambda a: a.update(priority=["I-77"]),
        lambda a: a["issues"][0].update(settlement_document=""),
    ],
)
def test_bad_model_output_falls_back_to_sample(facts, mutate):
    ans = model_answer(facts)
    mutate(ans)
    out = investigate(facts, mock(msg(ans)))
    sample = investigate(facts, SampleDecisionClient())
    assert "fallback" in out["decider"]
    assert out["issues"] == sample["issues"] and out["flags"] == sample["flags"]


@pytest.mark.parametrize(
    "bad",
    [httpx.Response(500), httpx.Response(401), msg("no json"), msg("{bad json}"), msg("[1]")],
)
def test_http_and_shape_errors_fall_back(facts, bad):
    out = investigate(facts, mock(bad))
    assert "fallback" in out["decider"] and out["issues"]


def test_one_retry_on_transient_failure_then_success(facts):
    c = mock([httpx.Response(529), msg(model_answer(facts))])
    assert investigate(facts, c)["decider"] == "claude"
    c = mock([httpx.Response(429), httpx.Response(429), msg(model_answer(facts))])
    assert "fallback" in investigate(facts, c)["decider"]  # only one retry
    c = mock(lambda r: (_ for _ in ()).throw(httpx.ConnectTimeout("t")))
    assert "fallback" in investigate(facts, c)["decider"]


def test_no_issues_means_no_model_call():
    empty = {"checks": [], "fields": {}, "clauses": [], "refs": []}
    seen: list = []
    out = investigate(empty, mock(msg({}), seen))
    assert out["issues"] == [] and seen == []


def partner_inputs(facts):
    inv = investigate(facts, SampleDecisionClient())
    mem = [
        {"text": "Topic: stock | Explanation: festival season", "visit_label": "Visit 1"},
        {"text": "Topic: stock | Explanation: bulk order", "visit_label": "Visit 2"},
    ]
    return {"checks": facts["checks"], "refs": facts["refs"]}, inv, mem


def test_live_partner_uses_model_questions_but_never_its_checklist(facts):
    base, inv, mem = partner_inputs(facts)
    ans = {
        "officer_questions": ["Which reason for the stock jump is correct?", "Q2?", "Q3?"],
        "owner_checklist": ["Your printed tax invoice.", "A clear photo of the registration page."],
    }
    seen: list = []
    c = mock(msg(ans), seen)
    out = partner(base, inv, mem, c)
    assert out["decider"] == "claude"
    assert out["officer_questions"] == ans["officer_questions"]
    sample = partner(base, inv, mem, SampleDecisionClient())
    # what the owner is asked to bring comes from the case's rules, not from the model
    assert out["owner_checklist"] == sample["owner_checklist"]
    assert out["visit_comparison"] == sample["visit_comparison"]  # computed, not the model's
    assert out["shifting_explanations"] == ["stock"] and out["concerns"] == sample["concerns"]
    assert "Rajesh" not in seen[0]["messages"][0]["content"]


def test_partner_owner_checklist_still_passes_client_safety_gate(facts):
    base, inv, mem = partner_inputs(facts)
    ans = {
        "officer_questions": ["a?", "b?", "c?"],
        "owner_checklist": [
            "Fix the HARD_FAIL on S-002",
            "We flagged fraud risk",
            "Bring the lease.",
        ],
    }
    out = partner(base, inv, mem, mock(msg(ans)))
    assert "Bring the lease." not in out["owner_checklist"]  # invented items are never passed on
    assert not any("HARD_FAIL" in t or "fraud" in t for t in out["owner_checklist"])


@pytest.mark.parametrize(
    "ans",
    [
        {"officer_questions": ["only one?"], "owner_checklist": []},
        {"officer_questions": ["a?", "b?", "c?"], "owner_checklist": "not a list"},
        {"officer_questions": ["a?", "b?", "This is approved."], "owner_checklist": []},
        {"officer_questions": ["a?", "b?", "Email x@y.com?"], "owner_checklist": []},
        {"officer_questions": ["a?", "b?", 3], "owner_checklist": []},
    ],
)
def test_partner_bad_output_falls_back(facts, ans):
    base, inv, mem = partner_inputs(facts)
    out = partner(base, inv, mem, mock(msg(ans)))
    sample = partner(base, inv, mem, SampleDecisionClient())
    assert "fallback" in out["decider"]
    assert out["officer_questions"] == sample["officer_questions"]


def test_live_tasks_are_configurable_and_reported_honestly(facts, monkeypatch):
    c = ClaudeDecisionClient("k", live_tasks={"reply"}, client=httpx.Client())
    assert task_backend(c, "investigate") == "sample" and task_backend(c, "reply") == "claude"
    c = ClaudeDecisionClient("k", client=httpx.Client())
    assert all(task_backend(c, t) == "claude" for t in ("reply", "investigate", "partner"))
    from finai.agents.decision import make_decider

    for k in ("FINAI_DECISION_BACKEND", "FINAI_LIVE_TASKS"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("FINAI_DEMO_MODE", "1")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "k")
    monkeypatch.setenv("FINAI_LIVE_TASKS", "reply, partner")
    assert make_decider(Settings.from_env()).live_tasks == {"reply", "partner"}


def test_key_is_never_in_errors_or_output(facts):
    c = mock(httpx.Response(401, json={"error": "bad key k-test"}))
    with pytest.raises(DecisionError) as e:
        c.complete("investigate", facts)
    assert "k-test" not in str(e.value)
    assert "k-test" not in json.dumps(investigate(facts, c))
