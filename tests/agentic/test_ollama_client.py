import httpx
import pytest

from finai.agents.decision import DecisionError
from finai.agents.ollama_client import OllamaDecisionClient
from finai.ai.modelcall import ask


def _client(handler, **kw):
    return OllamaDecisionClient(
        "http://localhost:11434",
        "tiny",
        client=httpx.Client(transport=httpx.MockTransport(handler)),
        **kw,
    )


@pytest.mark.mocked_model
def test_json_mode_request_and_parsing():
    seen = {}

    def handler(req):
        seen["body"] = req.read().decode()
        return httpx.Response(200, json={"message": {"content": '{"action": "wait_for_worker"}'}})

    out = _client(handler).complete("supervisor_next_action", {"phase": "reading"})
    assert out == {"action": "wait_for_worker"}
    assert '"format":"json"' in seen["body"].replace(" ", "") and '"stream":false' in seen[
        "body"
    ].replace(" ", "")


def test_localhost_only_unless_explicitly_allowed():
    with pytest.raises(DecisionError):
        OllamaDecisionClient("http://example.com:11434", "m")
    assert OllamaDecisionClient("http://example.com:11434", "m", allow_remote=True).url
    with pytest.raises(DecisionError):
        OllamaDecisionClient("http://localhost:11434", "")


@pytest.mark.mocked_model
def test_bad_replies_become_unavailable_not_exceptions():
    bad = _client(lambda r: httpx.Response(200, json={"message": {"content": "not json at all"}}))
    assert ask(bad, "supervisor_next_action", {"phase": "reading"}).mode == "unavailable"
    down = _client(lambda r: httpx.Response(500))
    ans = ask(down, "supervisor_next_action", {"phase": "reading"})
    assert ans.mode == "unavailable" and ans.error == "model_error"


def test_model_call_refuses_identifiers_and_never_calls_sample():
    called = []
    c = _client(lambda r: called.append(1) or httpx.Response(200, json={}))
    ans = ask(c, "supervisor_next_action", {"note": "call 9876543210 or a@b.com"})
    assert ans.mode == "unavailable" and ans.error == "privacy_gate" and not called

    class S:
        name = "sample"

    assert ask(S(), "supervisor_next_action", {}).mode == "sample"
    assert ask(None, "supervisor_next_action", {}).mode == "unavailable"
