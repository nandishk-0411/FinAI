"""A busy or broken model leaves the case retryable, says so, and is picked up again by itself."""

import json

from tests.agentic.conftest import world  # noqa: F401  (fixture)
from tests.ai import synth
from tests.ai.agentic import Scripted, assign
from tests.ai.conftest import make_worker, new_case, upload

from finai.ai.llm import LlmError

GOOD = {
    "summary": "The documents were read.",
    "findings": [],
    "recommended_next_action": "officer_review",
    "uncertainty": "medium",
    "uncertainty_notes": "",
}


def drain(c, worker):
    for _ in range(30):
        r = worker.run_once()
        if r == "idle":
            left = c.svc.db.run("SELECT COUNT(*) AS n FROM processing_jobs WHERE status='queued'")
            if not left[0]["n"]:
                return
            c.svc.db.run("UPDATE processing_jobs SET next_attempt_at='2000-01-01T00:00:00+00:00'")


def outcome(c, aid):
    row = c.svc.db.run(
        "SELECT status, mode, outcome_json FROM ai_case_results WHERE application_id=?", (aid,)
    )[0]
    return row["status"], json.loads(row["outcome_json"])


def test_rate_limited_case_waits_honestly_and_resumes_when_the_model_is_back(world):  # noqa: F811
    aid = new_case(world)
    upload(world, aid, "gst.pdf", synth.digital_pdf([synth.GST_LINES]))
    assign(world, aid, world.officer)
    world.svc.cfg.ai_external = True
    down = Scripted(LlmError("rate_limited"))
    worker = make_worker(world, sample_mode=False, transport=down)
    drain(world, worker)
    status, out = outcome(world, aid)
    assert (
        status == "model_unavailable"
        and out["error_code"] == "rate_limited"
        and out["report"] is None
    )
    view = world.get(f"/api/officer/cases/{aid}/workspace", headers=world.officer).json()
    assert "temporarily unavailable" in view["ai_status"]["notice"]
    assert view["ai_brief"] is None or not view["ai_brief"].get("investigator")  # nothing made up
    assert world.svc.row(aid)["status"] != "decided"

    assert worker.run_once() != "resumed"  # not before the waiting time has passed
    world.svc.db.run("UPDATE ai_case_results SET updated_at='2000-01-01T00:00:00+00:00'")
    worker.transport = Scripted(GOOD)
    seen = [worker.run_once()]
    drain(world, worker)
    assert "resumed" in seen
    status, out = outcome(world, aid)
    assert status == "completed_local"
    assert out["report"]["summary"] == "The documents were read."
    view = world.get(f"/api/officer/cases/{aid}/workspace", headers=world.officer).json()
    assert view["ai_status"]["notice"] is None


def test_copilot_says_it_is_not_an_ai_answer_when_the_model_is_down(world):  # noqa: F811
    aid = new_case(world)
    upload(world, aid, "gst.pdf", synth.digital_pdf([synth.GST_LINES]))
    make_worker(world).drain()
    assign(world, aid, world.officer)
    world.app.state.case_transport = Scripted(LlmError("rate_limited"))
    out = world.post(
        f"/api/officer/cases/{aid}/copilot",
        headers=world.officer,
        json={"message": "What is missing?"},
    ).json()
    assert out["mode"] == "unavailable" and "not an AI answer" in out["note"]
