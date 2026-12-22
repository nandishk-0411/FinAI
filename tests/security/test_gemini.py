"""Gemini provider, with the network mocked: nothing in this file reaches Google."""

import json

import httpx
import pytest

from finai import egress
from finai.agents.decision import TransportDecisionClient, make_decider
from finai.ai.llm import GeminiTransport, LlmError, transport_from_env


def reply(text, status=200):
    body = {
        "candidates": [{"content": {"parts": [{"text": "hmm", "thought": True}, {"text": text}]}}]
    }
    return lambda request: httpx.Response(status, json=body, request=request)


def mocked(handler, **kw):
    t = GeminiTransport(
        "test-key", backoff=0, client=httpx.Client(transport=httpx.MockTransport(handler)), **kw
    )
    return t


def test_request_shape_keeps_the_key_in_a_header_and_reads_only_answer_parts():
    egress.bind_policy(lambda: True)
    seen = []

    def handle(request):
        seen.append(request)
        return reply('{"ok": true}')(request)

    assert mocked(handle).complete("system", "user") == '{"ok": true}'
    r = seen[0]
    assert r.url.host == "generativelanguage.googleapis.com"
    assert r.url.path.endswith("/gemini-3.5-flash-lite:generateContent")
    assert r.headers["x-goog-api-key"] == "test-key" and "key" not in str(r.url)
    body = json.loads(r.content)
    assert body["generationConfig"]["responseMimeType"] == "application/json"
    assert body["systemInstruction"]["parts"][0]["text"] == "system"


def test_blocked_when_external_ai_is_off_and_rate_limits_are_reported():
    calls = []

    def limited(request):
        calls.append(1)
        return httpx.Response(429, request=request)

    egress.bind_policy(lambda: False)
    with pytest.raises(LlmError, match="external_processing_disabled"):
        mocked(limited).complete("s", "u")
    assert calls == []
    egress.bind_policy(lambda: True)
    with pytest.raises(LlmError, match="rate_limited"):
        mocked(limited).complete("s", "u")
    assert len(calls) == 3  # bounded, then give up and let the caller keep the case retryable


def test_the_free_tier_never_gets_real_customer_data(monkeypatch):
    egress.bind_policy(lambda: True)
    monkeypatch.setenv("FINAI_REAL_KYC_ALLOWED", "1")
    with pytest.raises(LlmError, match="external_processing_disabled"):
        mocked(reply("{}")).complete("s", "u")
    monkeypatch.setenv("FINAI_GEMINI_BILLED", "1")
    assert mocked(reply("{}")).complete("s", "u") == "{}"


def test_a_model_id_cannot_redirect_the_request():
    egress.bind_policy(lambda: True)
    with pytest.raises(LlmError, match="not_configured"):
        mocked(reply("{}"), model="x/../../evil?").complete("s", "u")


def test_one_setting_drives_both_model_paths(monkeypatch, tmp_path):
    monkeypatch.setenv("FINAI_LLM_PROVIDER", "gemini")
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.delenv("FINAI_DECISION_PROVIDER", raising=False)

    class Cfg:
        decision_backend = ""
        anthropic_key = ""

    d = make_decider(Cfg())
    assert isinstance(d, TransportDecisionClient) and d.name == "gemini" and d.external
    assert isinstance(transport_from_env(), GeminiTransport)


def test_a_timeout_is_tried_once_more_and_then_reported():
    egress.bind_policy(lambda: True)
    calls = []

    def slow(request):
        calls.append(1)
        if len(calls) == 1:
            raise httpx.ReadTimeout("slow", request=request)
        return reply('{"ok": 1}')(request)

    assert mocked(slow).complete("s", "u") == '{"ok": 1}' and len(calls) == 2

    def dead(request):
        raise httpx.ReadTimeout("slow", request=request)

    with pytest.raises(LlmError, match="timeout"):
        mocked(dead).complete("s", "u")
