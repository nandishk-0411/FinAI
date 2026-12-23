"""Names the older reader left readable: several people on one line, capitals, lists, prose."""

import json
import time
from types import SimpleNamespace

import pytest
from tests.agentic.conftest import world  # noqa: F401  (fixture)
from tests.ai import synth
from tests.ai.agentic import assign, uid
from tests.ai.conftest import make_worker, new_case, upload

from finai.agent1.shield import leaks, mask
from finai.agents.decision import TransportDecisionClient
from finai.agents.facts import build_facts
from finai.ai import copilot, visits
from finai.ai.privacy import PrivacyGate

PEOPLE = ("Vikram", "VIKRAM", "Shah", "SHAH", "Asha", "ASHA", "Patel", "PATEL", "Ravi", "Nair")


@pytest.mark.parametrize(
    "line",
    [
        "Partner 1: Vikram Shah Partner 2: Asha Patel PAN: SYNTF1978R Profit sharing: equal",
        "Partner 1: VIKRAM SHAH Partner 2: ASHA PATEL",
        "Owner: ASHA PATEL",
        "Director: Asha Patel Director: Ravi Nair",
        "Partners: Asha Patel and Ravi Nair",
        "Signatories: Asha Patel, Ravi Nair & V. Shah",
        "Proprietor: A K Shah",
        "Proprietor: Pan Shah",  # a word that is also a label
        "Owner name: Date Patel",
        "Partners: ASHA PATEL AND VIKRAM SHAH AND RAVI NAIR",
        "Partners: Asha Patel / Vikram Shah",
        "Partners: Asha Patel, and Vikram Shah",
        "Partners: 1. Asha Patel 2. Vikram Shah",
        "Partners: (1) Asha Patel, (2) Vikram Shah",
        "Partner 1: Vikram Shah Partner 2 name: Asha Patel",
        "Partner 1: Vikram Shah (50%), Asha Patel (50%)",
        "Partner Name: Asha Patel",
        "Owner: Asha Ravi Nair Vikram Shah Patel",
    ],
)
def test_every_labelled_name_on_the_line_is_masked(line):
    out = mask(line, strict=True).text
    assert not [p for p in PEOPLE if p in out], out
    assert not leaks(out)
    assert not [p for p in PEOPLE if p in PrivacyGate().sanitize_text(line)]


def test_a_closing_initial_is_part_of_the_name():
    assert mask("Owner: Ramesh K").text == "Owner: [NAME]"


def test_a_very_long_line_is_masked_quickly():
    for line in (
        "Partners: " + "Asha Patel and " * 5000,
        "Owner: " + "A " * 20000,
        "Partners: " + "1. " * 20000,
    ):
        start = time.perf_counter()
        mask(line)
        assert time.perf_counter() - start < 2


def test_the_masker_does_not_block_its_own_pseudonyms_or_labels():
    gate = PrivacyGate()
    text = gate.sanitize_text("Partner 1: Vikram Shah Partner 2: Asha Patel PAN: SYNTF1978R")
    gate.egress_check({"text": text})  # would raise if PERSON_A counted as a name
    assert "PERSON_A" in text and "PERSON_B" in text and "PAN" in text


CLAUSE = (
    "Clause 9: Between Asha Patel and Ravi Nair, any loan needs the signature of both partners."
)


def test_names_in_clause_prose_never_reach_a_model():
    reader = {
        "documents": [
            {
                "source_file": "deed.txt",
                "fields": [
                    {"name": "free_text", "value": CLAUSE, "sure": True, "line": 9}
                    | {"suspected_injection": False}
                ],
            }
        ]
    }
    facts = build_facts(reader, {"checks": []})
    sent = []

    class Spy:
        name, model, external = "gemini", "m", True

        def complete(self, system, user, max_tokens):
            sent.append(user)
            return "{}"

    TransportDecisionClient(Spy()).complete("investigate", facts)
    assert sent and "FILE_1:9" in sent[0]  # the filename is an alias too
    assert not [p for p in PEOPLE if p in sent[0]]
    assert "sign" in json.loads(sent[0])["clauses"][0]["text"]  # the point of the clause survives


def test_case_facts_returned_to_an_officer_hold_no_names(world):  # noqa: F811
    aid = new_case(world)
    upload(world, aid, "deed.pdf", synth.digital_pdf([["Partnership Deed", CLAUSE]]))
    make_worker(world).drain()
    assign(world, aid, world.officer)
    first = world.post(f"/api/applications/{aid}/analyze", headers=world.officer)
    tool = world.post(
        "/api/officer/mcp/invoke",
        headers=world.officer,
        json={"tool": "get_application_context", "args": {"application_id": aid}},
    )
    for r in (first, tool):
        assert r.status_code == 200, r.text
        assert not [p for p in PEOPLE if p in r.text]


TYPED = [
    "Owner: asha patel wants help",
    "partner: Asha patel",
    "my partner asha patel has not signed, what is missing?",
    "Is vikram shah allowed to sign for ASHA PATEL?",
    "asha-patel and Ravi.Nair both own the shop",
    "\u0938\u093e\u091d\u0947\u0926\u093e\u0930: \u0906\u0936\u093e \u092a\u091f\u0947\u0932 (asha patel)",
    "\u0aae\u0abe\u0ab2\u0abf\u0a95 \u0a86\u0ab6\u0abe \u0aaa\u0a9f\u0ac7\u0ab2",
    "please read asha_patel_pan.pdf again",
    "please read asha_patel_pan.json again",
    "Is [Asha Patel] the owner, or doc-asha or PERSON_ASHA?",
]
SECRET = (
    "asha",
    "patel",
    "vikram",
    "shah",
    "ravi",
    "nair",
    "\u0906\u0936\u093e",
    "\u0a86\u0ab6\u0abe",
)


class Spy:
    name, model, external, mode = "gemini", "m", True, "live"

    def __init__(self, answer):
        self.sent, self.answer = [], answer

    def complete(self, system, user, max_tokens):
        self.sent.append(user)
        return json.dumps(self.answer)


@pytest.mark.parametrize("typed", TYPED)
def test_a_name_typed_in_the_owner_chat_never_reaches_a_model(typed):
    spy = Spy({"text": "Please send FILE_1.", "citations": []})
    out = TransportDecisionClient(spy).complete(
        "reply",
        {
            "audience": "owner",
            "question": typed,
            "checklist": ["asha_patel_pan.pdf: please send a clearer copy."],
            "issues": [],
            "memory": [{"visit_label": "Visit 1", "text": "Vikram Shah said the total is wrong."}],
            "refs": [],
            "status_text": "With the team.",
        },
    )
    assert spy.sent and not [n for n in SECRET if n in spy.sent[0].lower()], spy.sent[0]
    assert out["text"] == "Please send asha_patel_pan.pdf."  # the person sees the real filename


def test_a_name_typed_in_the_copilot_never_reaches_a_model(world):  # noqa: F811
    aid = new_case(world)
    upload(world, aid, "asha_patel_pan.pdf", synth.digital_pdf([["Tax Invoice", "Qty: 40"]]))
    make_worker(world).drain()
    assign(world, aid, world.officer)
    me = SimpleNamespace(id=uid(world, world.officer), role="officer", full_name="Officer")
    for typed in TYPED:  # each call also carries the earlier questions as history
        spy = Spy({"action": "final", "answer": "Nothing found.", "citations": []})
        try:
            copilot.ask(world.svc, world.svc.ai_queue, aid, me, typed, spy, True)
        except copilot.CopilotError:  # a labelled name is refused before anything is stored or sent
            assert not spy.sent
            continue
        assert len(spy.sent) == 1
        assert not [n for n in SECRET if n in spy.sent[0].lower()], spy.sent


def test_an_ordinary_question_still_reaches_the_model_in_full():
    from finai.redaction import typed_text

    for q in (
        "Which documents disagree with each other?",
        "What should the owner be asked to send?",
        "Why is my GST certificate still missing, and what happens next?",
        "Does the total of 51,000 match quantity 40 and rate 1250?",
        "I can't open the invoice. Please check again!",
    ):
        assert "[HIDDEN]" not in typed_text(q), typed_text(q)


def test_numbers_typed_in_pieces_are_hidden():
    from finai.redaction import typed_text

    for t in ("account 123456 789012 34", "born 12 3 1987", "call 98765-43210"):
        assert not any(c.isdigit() for c in typed_text(t)), typed_text(t)
    assert "51,000" in typed_text("the total is 51,000")


def test_a_reason_the_officer_typed_never_reaches_a_model(world):  # noqa: F811
    """The reason is part of what the owner must do, so it is inside the requirements sent on."""
    aid = new_case(world)
    doc = upload(world, aid, "vikram.pdf", synth.digital_pdf([["Tax Invoice", "Qty: 40"]]))
    upload(
        world, aid, "deed.pdf", synth.digital_pdf([["Partnership Deed", "Partner 1: Ravi Nair"]])
    )
    make_worker(world).drain()
    assign(world, aid, world.officer)
    r = world.post(
        f"/api/officer/cases/{aid}/documents/{doc['id']}/request-replacement",
        headers=world.officer,
        json={"reason": "Please ask Asha Patel to sign page two again."},
    )
    assert r.status_code == 200, r.text
    spy = Spy({"text": "Please send the file.", "citations": [], "officer_questions": []})
    world.svc.live_decider = TransportDecisionClient(spy)
    world.svc.chat(SimpleNamespace(id=uid(world, world.owner), role="owner"), aid, "What next?")
    visits.prepare_partner(world.svc, aid)
    me = SimpleNamespace(id=uid(world, world.officer), role="officer", full_name="Officer")
    for tool in ("explain_missing_requirements", "get_case_history", "draft_customer_request"):
        loop = Spy(None)
        replies = [
            {"action": "tool", "tool": tool, "args": {}},
            {"action": "final", "answer": "Done.", "citations": []},
        ]
        loop.complete = lambda s, u, n, r=replies, sent=loop.sent: (
            sent.append(u) or json.dumps(r[min(len(sent), 2) - 1])
        )
        copilot.ask(world.svc, world.svc.ai_queue, aid, me, "What is needed?", loop, True)
        spy.sent += loop.sent
    assert len(spy.sent) >= 8
    assert any("sign page two" in s for s in spy.sent)  # the useful part stays
    assert not [n for n in SECRET if n in " ".join(spy.sent).lower()]


def test_a_hosted_decision_service_gets_the_same_masked_facts():
    from finai.agents.decision import outbound

    facts = {"question": "is asha patel the owner", "typed": ["Ask Ravi Nair"]}
    facts |= {"checklist": ["bill.pdf: Ask Ravi Nair"], "memory": [{"text": "Vikram Shah came"}]}
    out = json.dumps(outbound(facts)).lower()
    assert not [n for n in SECRET if n in out] and "typed" not in out
