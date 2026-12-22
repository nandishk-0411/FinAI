import json

import httpx
import pytest

from finai.agents.decision import (
    ClaudeDecisionClient,
    DecisionError,
    SampleDecisionClient,
    make_decider,
)
from finai.agents.reply_assistant import OWNER_FALLBACK, reply
from finai.config import Settings

pytestmark = pytest.mark.usefixtures("external_ai_allowed")

CTX = {
    "status": "in_review",
    "investigator": {"issues": []},
    "case_partner": {"owner_checklist": ["A printed tax invoice."]},
    "smart": {"checks": [{"id": "C-1"}]},
    "memory": [],
}


def client(handler, live_tasks=frozenset({"reply"})):
    """Reply-only by default: the investigate/partner tasks are covered in tests/agents."""
    return ClaudeDecisionClient(
        "k-test",
        client=httpx.Client(transport=httpx.MockTransport(handler)),
        live_tasks=live_tasks,
        backoff=0,
    )


def answer(text, seen=None):
    def handler(req: httpx.Request) -> httpx.Response:
        if seen is not None:
            seen.append((req.headers["x-api-key"], json.loads(req.content)))
        return httpx.Response(200, json={"content": [{"type": "text", "text": text}]})

    return handler


def test_live_reply_is_used_and_sends_only_masked_facts():
    seen: list = []
    c = client(
        answer('Sure: {"text": "Please bring the printed invoice.", "citations": ["C-1"]}', seen)
    )
    out = reply("officer", "what is missing?", CTX, c)
    assert out["text"] == "Please bring the printed invoice."
    assert out["citations"] == ["C-1"] and out["decider"] == "claude"
    key, body = seen[0]
    assert key == "k-test" and body["model"] == "claude-sonnet-5-5"
    sent = json.loads(body["messages"][0]["content"])
    assert sent["audience"] == "officer" and "question" in sent


def test_owner_never_gets_a_promise_even_from_the_model():
    c = client(answer('{"text": "You will be approved next week.", "citations": []}'))
    assert reply("owner", "will I get it?", CTX, c)["text"] == OWNER_FALLBACK


def test_unknown_citations_are_dropped():
    c = client(answer('{"text": "See it.", "citations": ["C-1", "X-99"]}'))
    assert reply("officer", "why?", CTX, c)["citations"] == ["C-1"]


@pytest.mark.parametrize("body", ["no json here", '{"text": 5}', "{bad json}"])
def test_bad_model_output_is_reported_unavailable_never_replaced_by_sample_text(body):
    out = reply("owner", "what do I need?", CTX, client(answer(body)))
    assert out["decider"].startswith("unavailable") and "not an AI answer" in out["text"]
    assert "printed tax invoice" not in out["text"]


def test_http_failure_falls_back_and_other_tasks_stay_deterministic():
    c = client(lambda r: httpx.Response(500))
    assert reply("owner", "status?", CTX, c)["decider"].startswith("unavailable")
    facts = {"checks": [], "issues": [], "memory": []}
    assert c.complete("partner", facts) == SampleDecisionClient().complete("partner", facts)


def test_backend_selection(monkeypatch):
    for k in ("FINAI_DECISION_BACKEND", "ANTHROPIC_API_KEY", "FINAI_DECISION_KEY"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("FINAI_DEMO_MODE", "1")
    assert make_decider(Settings.from_env()).name == "sample"
    monkeypatch.setenv("ANTHROPIC_API_KEY", "k")
    assert make_decider(Settings.from_env()).name == "claude"
    monkeypatch.setenv("FINAI_DECISION_BACKEND", "sample")
    assert make_decider(Settings.from_env()).name == "sample"
    with pytest.raises(DecisionError):
        ClaudeDecisionClient("")


def test_claude_does_not_label_non_live_tasks_as_claude():
    from finai.agents.case_partner import partner
    from finai.agents.decision import task_backend

    c = client(lambda r: httpx.Response(500))
    assert task_backend(c, "investigate") == "sample"
    assert task_backend(c, "reply") == "claude"
    out = partner({"checks": [], "memory": []}, {"issues": []}, [], c)
    assert out["decider"] == "sample"
