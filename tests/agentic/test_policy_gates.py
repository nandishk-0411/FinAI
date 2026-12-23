"""External-model policy, identity-mismatch approval gate, and phone numbers glued to labels."""

import pytest
from tests.ai.agentic import ready_case

from finai.ai.modelcall import ask
from finai.ai.privacy import IN_PHONE


class Hosted:
    name = "claude"
    called = 0

    def complete(self, task, payload):
        self.called += 1
        return {"action": "complete"}


def test_a_hosted_model_is_not_called_unless_external_ai_is_allowed():  # mocked model
    model = Hosted()
    ans = ask(model, "supervisor_next_action", {"n": 1})
    assert (ans.mode, ans.error, model.called) == ("unavailable", "external_not_allowed", 0)
    assert ask(model, "supervisor_next_action", {"n": 1}, allow_external=True).mode == "model"


def test_approve_is_refused_while_the_pipeline_shows_a_gstin_pan_mismatch(world):
    aid, *_ = ready_case(
        world,
        pan_lines=[
            "Income Tax Department  Permanent Account Number Card",
            "PAN: ZZZZZ9999Z",
            "Name: Test Traders",
        ],
    )
    r = world.post(
        f"/api/officer/applications/{aid}/decision",
        headers=world.officer,
        json={"decision": "APPROVE", "reason": "Reviewed the documents carefully."},
    )
    assert r.status_code == 409 and "GSTIN" in r.text, r.text


@pytest.mark.parametrize(
    "text", ["Ph_9876543210", "mob9876543210", "Ph-9876543210", "tel_+919876543210"]
)
def test_phone_glued_to_a_label_is_detected_by_the_model_egress_gate(text):
    assert IN_PHONE.search(text), text
