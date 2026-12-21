"""Real local-model smoke test. Runs only when FINAI_OLLAMA_URL is set and reachable, e.g.

    FINAI_OLLAMA_URL=http://localhost:11434 FINAI_OLLAMA_MODEL=llama3.2 pytest tests/ai/test_supervisor_live_model.py

Nothing here is mocked: a genuine model answers the supervisor's typed question. Small models can
answer badly; the test therefore asserts the CONTRACT (validated action or an honest fallback), not
that the model is clever.
"""

import os

import pytest

URL = os.environ.get("FINAI_OLLAMA_URL")
pytestmark = pytest.mark.skipif(not URL, reason="FINAI_OLLAMA_URL is not set")


def _client():
    from finai.agents.ollama_client import OllamaDecisionClient

    c = OllamaDecisionClient(URL, os.environ.get("FINAI_OLLAMA_MODEL", ""))
    if not c.reachable():
        pytest.skip("Ollama not reachable")
    return c


def test_real_model_drives_the_supervisor_with_validated_actions(tmp_path):
    from tests.agentic.conftest import actions, make_worker, synth, uploaded_case  # noqa: F401
    from tests.ai.conftest import new_case, upload

    client = _client()
    from fastapi.testclient import TestClient
    from tests.api.apihelp import PW, make_settings, signup

    from finai.ai.supervisor import Supervisor
    from finai.api.app import create_app

    cfg = make_settings(tmp_path, ai_pipeline=True, demo_mode=True, seed_demo=True,
                        seed_demo_cases=False, seed_password=PW, agentic_supervisor=True)  # fmt: skip
    cfg.db_path = str(tmp_path / "t.db")
    c = TestClient(create_app(settings=cfg, workspace=tmp_path))
    c.owner = signup(c, "client", "owner@example.com")
    signup(c, "officer", "off@example.com")
    c.svc, c.queue = c.app.state.svc, c.app.state.svc.ai_queue
    aid = new_case(c)
    upload(c, aid, "gst.pdf", synth.digital_pdf([synth.GST_LINES]))
    upload(c, aid, "pan.pdf", synth.digital_pdf([synth.PAN_LINES]))
    make_worker(c).drain()
    sup = Supervisor(c.svc, c.queue, decider=client)
    sup.on_upload(aid, "manual")
    for _ in range(8):
        if sup.tick(aid)["executed"] == 0:
            break
    acts = actions(c, aid)
    assert acts, "the supervisor must make progress with or without a good model"
    assert {a["mode"] for a in acts} <= {"model", "deterministic"}
    for a in acts:  # every action is labelled honestly; fallbacks say why
        assert (a["mode"] == "model") == (a["fallback_reason"] is None)
    print("live model:", client.model, "modes:", [a["mode"] for a in acts])
