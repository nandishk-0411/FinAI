"""The demonstration blockers: what the chatbot, Case Partner, copilot and /analyze may claim."""

from tests.ai import synth
from tests.ai.agentic import ready_case
from tests.ai.conftest import make_worker, new_case, upload

from finai.agents.case_partner import partner
from finai.agents.decision import TransportDecisionClient
from finai.ai.copilot import CopilotTools


class Model:
    name, model, external, mode = "gemini", "mock", False, "live"

    def __init__(self, reply):
        self.reply, self.calls = reply, 0

    def complete(self, system, user, max_tokens=1500):
        self.calls += 1
        return self.reply


def stages(c, aid):
    return [(d["id"], d["stage"]) for d in c.svc.documents(aid)]


def unreadable_case(c):
    aid = new_case(c)
    upload(c, aid, "scan.pdf", synth.scanned_pdf([["blurry"]]))
    make_worker(c).drain()
    return aid


def test_chatbot_cannot_leave_out_a_required_replacement(world):
    aid = unreadable_case(world)
    world.svc.live_decider = TransportDecisionClient(
        Model('{"text": "Nothing else is needed. We will let you know.", "citations": []}')
    )
    r = world.post(
        f"/api/owner/applications/{aid}/chat",
        headers=world.owner,
        json={"message": "What do you still need from me?"},
    ).json()
    assert "scan.pdf" in r["reply"]["body"] and "Nothing else" not in r["reply"]["body"]


def test_analyze_never_overwrites_the_workers_document_stages(world):
    aid, *_ = ready_case(world)
    before = stages(world, aid)
    world.svc.ocr = None
    r = world.post(f"/api/applications/{aid}/analyze", headers=world.owner)
    assert r.status_code == 200, r.text
    assert stages(world, aid) == before


FACTS = {"checks": [], "fields": {}, "refs": [], "clauses": []}


def test_case_partner_requirements_come_only_from_the_case():
    model = Model(
        '{"officer_questions": [{"ref": "d1", "question": "Can you send a clearer scan?"},'
        ' {"ref": "made-up", "question": "Please bring your passport."}],'
        ' "owner_checklist": ["Passport of every owner"]}'
    )
    supported = [{"ref": "d1", "text": "invoice.png: upload a clearer copy.", "required": True}]
    out = partner(FACTS, {"issues": []}, [], TransportDecisionClient(model), supported)
    assert out["owner_checklist"] == ["invoice.png: upload a clearer copy."]
    assert "passport" not in " ".join(out["officer_questions"]).lower()
    assert out["decider"] == "gemini"


def test_no_model_name_without_a_model_call():
    model = Model("{}")
    out = partner(FACTS, {"issues": []}, [], TransportDecisionClient(model), [])
    assert model.calls == 0 and "gemini" not in out["decider"]


def test_a_cited_document_resolves_to_its_lines_and_invented_ids_do_not(world):
    aid, g, _ = ready_case(world)
    tools = CopilotTools(world.svc, world.queue, aid, None)
    lines = tools.resolve([g["id"]])
    assert lines and all(i.startswith(g["id"] + ":") and i in tools.index for i in lines)
    assert tools.resolve(["doc-invented"]) == ["doc-invented"]
