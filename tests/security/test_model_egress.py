"""With external AI off, no agent may put a single byte on the network; with it on, each one does.

The capture sits under httpx itself (`HTTPTransport.handle_request`), so it sees every real request
whatever class made it. The test client uses its own in-process transport and is not captured.
"""

import pathlib
import re

import httpx
import pytest
from fastapi.testclient import TestClient
from tests.ai import synth
from tests.ai.conftest import make_worker, new_case, upload
from tests.api.apihelp import PW, make_settings, signup

from finai import egress
from finai.agents.decision import ClaudeDecisionClient, ClefClient, DecisionError, JevClient
from finai.agents.ollama_client import OllamaDecisionClient
from finai.ai.llm import AnthropicTransport, LlmError, OpenAiCompatTransport, transport_from_env
from finai.api.app import create_app

SRC = pathlib.Path(__file__).resolve().parents[2] / "src" / "finai"


@pytest.fixture()
def wire(monkeypatch):
    sent: list[httpx.Request] = []

    def handle(self, request):
        sent.append(request)
        return httpx.Response(500, request=request)

    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", handle)
    before = egress._policy
    yield sent
    egress._policy = before


CLIENTS = {
    "jev": lambda: JevClient("https://models.example.com/decide", "k").complete("reply", {}),
    "clef": lambda: ClefClient("https://models.example.com/decide", "k").complete("reply", {}),
    "claude": lambda: ClaudeDecisionClient("k", retries=0).complete("reply", {}),
    "ollama_remote": lambda: OllamaDecisionClient(
        "https://gpu.example.com", "m", allow_remote=True
    ).complete("supervisor_next_action", {}),
    "anthropic": lambda: AnthropicTransport("k").complete("s", "u"),
    "openai_remote": lambda: OpenAiCompatTransport("https://api.example.com/v1", "m").complete(
        "s", "u"
    ),
    "lookalike": lambda: OpenAiCompatTransport("http://localhost.example.com/v1", "m").complete(
        "s", "u"
    ),
    "userinfo": lambda: OpenAiCompatTransport("http://localhost@example.com/v1", "m").complete(
        "s", "u"
    ),
}


@pytest.mark.parametrize("name", CLIENTS)
def test_every_model_client_is_blocked_when_external_ai_is_off(name, wire):
    egress.bind_policy(lambda: False)
    with pytest.raises((DecisionError, LlmError)):
        CLIENTS[name]()
    assert wire == []
    egress.bind_policy(lambda: True)  # positive control: the same call really does go out
    with pytest.raises((DecisionError, LlmError)):
        CLIENTS[name]()
    assert wire


def test_loopback_models_stay_usable_with_external_ai_off(wire):
    egress.bind_policy(lambda: False)
    for url in ("http://localhost:11434/v1", "http://127.0.0.1:8080/v1", "http://[::1]:9/v1"):
        with pytest.raises(LlmError):
            OpenAiCompatTransport(url, "m").complete("s", "u")
    assert len(wire) == 3


def test_no_module_talks_to_a_model_except_through_the_gate():
    model_url = re.compile(
        r"generativelanguage|api\.anthropic\.com|/chat/completions|/api/chat\"|FINAI_DECISION_URL"
    )
    direct = re.compile(r"(?:\.http|\bhttp|httpx)\.(?:post|get|request|stream|send)\(")
    offenders = []
    for f in SRC.rglob("*.py"):
        text = f.read_text(encoding="utf-8")
        if f.name != "egress.py" and model_url.search(text) and direct.search(text):
            offenders.append(f.relative_to(SRC).as_posix())
    assert offenders == []


def _app(tmp_path, monkeypatch, *, external: bool, env: dict | None = None, **over):
    for k, v in (
        env or {"FINAI_LLM_PROVIDER": "anthropic", "ANTHROPIC_API_KEY": "test-key"}
    ).items():
        monkeypatch.setenv(k, v)
    cfg = make_settings(
        tmp_path,
        ai_pipeline=True,
        demo_mode=True,
        seed_demo=True,
        seed_demo_cases=False,
        seed_password=PW,
        agentic_supervisor=True,
        **({"anthropic_key": "test-key", "decision_backend": "claude"} | over),
        ai_external=external,
    )
    cfg.db_path = str(tmp_path / "e.db")
    app = create_app(settings=cfg, workspace=tmp_path)
    c = TestClient(app)
    c.owner = signup(c, "client", "owner@example.com", "Asha Owner")
    c.officer = signup(c, "officer", "off@example.com", "Meera Officer")
    r = c.post("/api/auth/login", json={"email": "manager@kycbot.test", "password": PW})
    c.manager = {"Authorization": f"Bearer {r.json()['token']}"}
    c.svc, c.queue = app.state.svc, app.state.svc.ai_queue
    c.svc.db.run("UPDATE users SET is_active=0 WHERE email='officer@kycbot.test'")
    return c


def _drive_every_agent(c, started=lambda aid: None) -> dict[str, int]:
    """Run each agent once; returns how many HTTP answers were not server errors."""
    aid = new_case(c)
    started(aid)
    upload(c, aid, "gst.pdf", synth.digital_pdf([synth.GST_LINES]))
    upload(c, aid, "pan.pdf", synth.digital_pdf([synth.PAN_LINES]))
    wrong = ["TAX INVOICE", "Invoice No: INV-77", "Quantity: 10", "Rate: 150", "Total: 1600"]
    upload(c, aid, "invoice.pdf", synth.digital_pdf([wrong]))  # gives the explanations a finding
    upload(c, aid, "bank.pdf", b"%PDF-1.4 damaged")  # makes the supervisor and comms agent act
    make_worker(c, sample_mode=False, transport=transport_from_env()).drain()
    oid = c.svc.db.run("SELECT id FROM users WHERE email='off@example.com'")[0]["id"]
    c.svc.db.run("UPDATE applications SET assigned_officer_id=? WHERE id=?", (oid, aid))
    calls = [
        c.post(
            f"/api/officer/cases/{aid}/copilot",
            headers=c.officer,
            json={"message": "What is missing?"},
        ),
        c.post(f"/api/officer/cases/{aid}/report/refresh", headers=c.officer),
        c.get(f"/api/owner/applications/{aid}/overview", headers=c.owner),
        c.get(f"/api/owner/applications/{aid}/summary", headers=c.owner),
        c.post(
            f"/api/owner/applications/{aid}/chat",
            headers=c.owner,
            json={"message": "Where is my file?"},
        ),
        c.post(f"/api/applications/{aid}/analyze", headers=c.officer),
        c.post(
            f"/api/applications/{aid}/chat", headers=c.owner, json={"message": "Where is my file?"}
        ),
    ]
    return {str(i): r.status_code for i, r in enumerate(calls)}


def test_no_agent_reaches_a_hosted_model_when_external_ai_is_off(tmp_path, monkeypatch, wire):
    c = _app(tmp_path, monkeypatch, external=False)
    codes = _drive_every_agent(c)
    assert all(v < 500 for v in codes.values()), codes
    assert [str(r.url) for r in wire] == []


def test_the_same_run_reaches_the_model_when_external_ai_is_on(tmp_path, monkeypatch, wire):
    c = _app(tmp_path, monkeypatch, external=True)
    _drive_every_agent(c)
    bodies = " ".join(r.content.decode("utf-8", "replace") for r in wire)
    assert wire and {r.url.host for r in wire} == {"api.anthropic.com"}
    from finai.agents.ollama_client import SYSTEMS

    seen = {
        t
        for t, s in SYSTEMS.items()
        if s[:60] in bodies.encode().decode("unicode_escape", "replace")
    }
    for task in ("supervisor_next_action", "communication_phrase"):
        assert task in seen, (task, sorted(seen))
    for marker in (
        "Reply Assistant",
        "for each issue",
        "prepare a call",
        "Investigator",
        "copilot",
    ):
        assert marker.lower() in bodies.lower(), marker


@pytest.mark.parametrize("external", [False, True])
def test_every_agent_uses_the_single_gemini_setting_and_obeys_the_switch(
    tmp_path,
    monkeypatch,
    wire,
    external,  # noqa: F811
):
    c = _app(
        tmp_path,
        monkeypatch,
        external=external,
        env={"FINAI_LLM_PROVIDER": "gemini", "GEMINI_API_KEY": "test-key"},
        decision_backend="",
        anthropic_key="",
    )
    _drive_every_agent(c)
    hosts = {r.url.host for r in wire}
    assert hosts == ({"generativelanguage.googleapis.com"} if external else set())
    if external:
        bodies = " ".join(r.content.decode("utf-8", "replace") for r in wire).lower()
        for marker in (
            "supervisor",
            "reply assistant",
            "for each issue",
            "prepare a call",
            "investigator",
            "copilot",
        ):
            assert marker in bodies, marker


def test_nothing_about_a_blocked_case_reaches_a_model(tmp_path, monkeypatch, wire):  # noqa: F811
    """Its files are not read; its chat, copilot and report must not reach Gemini either."""
    c = _app(
        tmp_path,
        monkeypatch,
        external=True,
        env={"FINAI_LLM_PROVIDER": "gemini", "GEMINI_API_KEY": "test-key"},
        decision_backend="",
        anthropic_key="",
    )
    codes = _drive_every_agent(c, lambda aid: monkeypatch.setenv("FINAI_HOLD_CASES", aid))
    assert all(v < 500 for v in codes.values()), codes
    assert [str(r.url) for r in wire] == []
    assert c.svc.db.run("SELECT count(*) n FROM document_extractions")[0]["n"] == 0
