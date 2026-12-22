"""Names the older reader left readable: several people on one line, capitals, lists, prose."""

import json

import pytest
from tests.agentic.conftest import world  # noqa: F401  (fixture)
from tests.ai import synth
from tests.ai.agentic import assign
from tests.ai.conftest import make_worker, new_case, upload

from finai.agent1.shield import leaks, mask
from finai.agents.decision import TransportDecisionClient
from finai.agents.facts import build_facts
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
    ],
)
def test_every_labelled_name_on_the_line_is_masked(line):
    out = mask(line, strict=True).text
    assert not [p for p in PEOPLE if p in out], out
    assert not leaks(out)
    assert not [p for p in PEOPLE if p in PrivacyGate().sanitize_text(line)]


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
    assert sent and "deed.txt:9" in sent[0]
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
