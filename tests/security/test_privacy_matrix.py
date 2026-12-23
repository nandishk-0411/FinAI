"""One made-up person, written many ways in many files. Follows every value to each place it could
come out: the outside model, the officer, the owner, the manager, the audit log and visit memory."""

import json

import pytest
from tests.agentic.conftest import make_worker, new_case, world  # noqa: F401
from tests.agentic.test_backend_gaps import officer_of
from tests.ai import synth
from tests.ai.conftest import upload

from finai.pii import sensitive_spans

NAME, HINDI, GUJARATI = "Kamala Varadarajan", "कमला वरदराजन", "કમલા વરદરાજન"
STREET = "Banyan"
VALUES = {
    "pan": "SYNTF1978R",
    "gstin": synth.valid_gstin(),
    "aadhaar": "2345 6789 0124",
    "account": "50100234567891",
    "phone": "9876501234",
    "email": "kamala.v@example.com",
}
DOCS = {
    "labelled.txt": f"""TAX INVOICE
Invoice No: INV-77
Proprietor: {NAME}
PAN: {VALUES["pan"]}
GSTIN: {VALUES["gstin"]}
Aadhaar: {VALUES["aadhaar"]}
Account Number: {VALUES["account"]}
Phone: {VALUES["phone"]}
Email: {VALUES["email"]}
Address: 14 {STREET} Road, Ahmedabad
Quantity: 35
Rate: 250
Total: 9750""",
    "no_labels.txt": f"""TAX INVOICE
Invoice No: INV-78
{NAME}
14 {STREET} Road
{VALUES["pan"]} {VALUES["phone"]}
{VALUES["account"]}
{VALUES["email"]}
Quantity: 10
Rate: 100
Total: 1000""",
    "spaced.txt": f"""TAX INVOICE
Invoice No: INV-79
P A N : S Y N T F 1 9 7 8 R
Phone 98765 01234
A/c 5010 0234 5678 91
{NAME.upper()}
Quantity: 10
Rate: 100
Total: 1100""",
    "hindi.txt": f"""TAX INVOICE
मालिक का नाम: {HINDI}
पता: 14 {STREET} Road
फोन: {VALUES["phone"]}
आधार: {VALUES["aadhaar"]}
Quantity: 10
Rate: 100
Total: 1200""",
    "gujarati.txt": f"""TAX INVOICE
માલિકનું નામ: {GUJARATI}
ફોન: {VALUES["phone"]}
PAN: {VALUES["pan"]}
Quantity: 10
Rate: 100
Total: 1300""",
}
WORDS = ("kamala", "varadarajan", "कमला", "वरदराजन", "કમલા", "વરદરાજન", STREET.lower())


def found(text: str) -> list[str]:
    """Which private values are in this text, however they are spaced."""
    low = text.lower()
    tight = "".join(c for c in low if c.isalnum())
    out = [w for w in WORDS if w in low]
    for k, v in VALUES.items():
        if "".join(c for c in v.lower() if c.isalnum()) in tight:
            out.append(k)
    return out


class Outside:
    """Stands where the outside model would be and keeps everything it was sent."""

    name, model, external, mode = "gemini", "m", True, "live"

    def __init__(self):
        self.sent = []

    def complete(self, system, user, max_tokens):
        self.sent.append(system + user)
        return json.dumps(
            {"text": "Please see your list.", "citations": [], "answer": "See above."}
            | {"action": "final", "officer_questions": []}
        )


@pytest.mark.parametrize("filename", DOCS)
def test_no_private_value_comes_out_anywhere(world, filename):  # noqa: F811
    from finai.agents.decision import TransportDecisionClient

    outside = Outside()
    world.svc.cfg.ai_external = True
    world.svc.live_decider = TransportDecisionClient(outside)
    world.app.state.case_transport = outside
    aid = new_case(world)
    doc = upload(world, aid, filename, DOCS[filename].encode(), ct="text/plain")
    make_worker(world, sample_mode=False, transport=outside).drain()
    h = officer_of(world, aid)
    world.svc.db.run(
        "UPDATE applications SET assigned_officer_id=? WHERE id=? AND assigned_officer_id IS NULL",
        (world.get("/api/auth/profile", headers=h).json()["id"], aid),
    )
    for q in ("What disagrees?", "What does the invoice say?"):
        r = world.post(f"/api/officer/cases/{aid}/copilot", headers=h, json={"message": q})
        assert r.status_code == 200, r.text
    world.post(
        f"/api/owner/applications/{aid}/chat", headers=world.owner, json={"message": "What next?"}
    )
    assert outside.sent, "the outside model was never asked, so this would prove nothing"
    assert {t: found(t) for t in outside.sent if found(t)} == {}

    seen = {}
    for who, url in {
        "workspace": f"/api/officer/cases/{aid}/workspace",
        "readings": f"/api/officer/applications/{aid}/ai",
        "officer report": f"/api/officer/cases/{aid}/report/download",
        "masked copy": f"/api/officer/cases/{aid}/documents/{doc['id']}/masked",
        "copilot history": f"/api/officer/cases/{aid}/copilot",
    }.items():
        r = world.get(url, headers=h)
        assert r.status_code == 200, (who, r.text)
        seen[who] = r.text
    for who, url in {
        "owner": f"/api/owner/applications/{aid}/overview",
        "owner report": f"/api/owner/applications/{aid}/report/download",
    }.items():
        seen[who] = world.get(url, headers=world.owner).text
    seen["manager"] = world.get("/api/manager/ops/overview", headers=world.manager).text
    seen["audit"] = json.dumps(world.svc.db.run("SELECT * FROM audit_log"), default=str)
    seen["memory"] = json.dumps(world.svc.db.run("SELECT * FROM case_memory_chunks"), default=str)
    assert {who: found(t) for who, t in seen.items() if found(t)} == {}


def test_the_strongest_identifiers_are_never_stored_in_a_reading(world):  # noqa: F811
    aid = new_case(world)
    for name, text in DOCS.items():
        upload(world, aid, name, text.encode(), ct="text/plain")
    make_worker(world).drain()
    stored = json.dumps(
        world.svc.db.run("SELECT result_json FROM document_extractions"), default=str
    )
    assert not {"aadhaar", "phone", "email"} & set(found(stored)), found(stored)


@pytest.mark.parametrize("value", VALUES.values(), ids=VALUES)
def test_each_identifier_is_recognised_on_its_own(value):
    from finai.redaction import safe_text, typed_text

    assert value not in safe_text(f"see {value} here")
    assert value not in typed_text(f"is {value} right?")
    if value not in (VALUES["email"], VALUES["account"]):
        assert sensitive_spans(value)
