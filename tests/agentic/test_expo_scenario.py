"""The core scenario of Documents/EXPO_ACCEPTANCE_TESTS.md, start to finish, on made-up documents."""

import pytest
from tests.agentic.conftest import make_worker, uploaded_case
from tests.agentic.test_backend_gaps import decide, officer_of, pdf, replace, workspace
from tests.ai.agentic import decision_body
from tests.ai.conftest import upload

INVOICE = ["Tax Invoice", "Invoice No: INV-35", "Quantity: 35", "Rate: 250", "Total: 9750"]
FIXED = [*INVOICE[:-1], "Total: 8750"]
DEED = [
    "Partnership Deed",
    "Firm Name: Test Traders",
    "Partner 1: Kamala Example",
    "PAN: SYNTF1978R",
    "Clause 9: Any loan needs the signature of both partners.",
]


def rows(c, sql, *args):
    return [dict(r) for r in c.svc.db.run(sql, args)]


def test_wrong_invoice_is_found_asked_for_replaced_and_decided_by_a_person(world):
    c = world
    # an owner uploads an invoice whose total is 1,000 too high, and a deed with another firm's PAN
    aid, _, _ = uploaded_case(c)
    inv = upload(c, aid, "invoice.pdf", pdf(INVOICE))
    deed = upload(c, aid, "deed.pdf", pdf(DEED))
    make_worker(c).drain()
    kinds = {d["document_id"]: d["type"] for d in workspace(c, aid)["documents"]}
    assert kinds[inv["id"]] == "tax_invoice" and kinds[deed["id"]] == "partnership_deed"

    # the rules find the sum, and say in words that nothing was checked with an official source
    checks = workspace(c, aid)["checks"]
    wrong = [k for k in checks if k["status"] == "discrepancy_found" and "8750" in str(k)]
    assert wrong and "9750" in str(wrong)
    assert any(k["status"] == "not_verified" for k in checks)

    # only the assigned officer sees the case
    h = officer_of(c, aid)
    other = c.officer2 if h is c.officer else c.officer
    assert c.get(f"/api/officer/cases/{aid}/workspace", headers=other).status_code == 404
    assert c.get(f"/api/owner/applications/{aid}/overview", headers=c.owner2).status_code == 404

    # approval is refused, and the attempt is on record
    assert decide(c, aid).status_code == 409
    assert not rows(c, "SELECT 1 FROM decisions WHERE packet_id=?", aid)
    audit = c.get("/api/manager/ops/audit?limit=100", headers=c.manager).json()
    assert audit["chain"]["ok"]
    assert any(e["action"] == "decision.blocked" and e["target"] == aid for e in audit["entries"])

    # the officer asks for that one file; the owner is asked once, with the reason
    reason = "The total should be 8750: 35 x 250. Please send the corrected invoice."
    url = f"/api/officer/cases/{aid}/documents/{inv['id']}/request-replacement"
    for _ in range(2):  # a second click changes nothing
        assert c.post(url, headers=h, json={"reason": reason}).status_code == 200
    owner_view = c.get(f"/api/owner/applications/{aid}/overview", headers=c.owner).json()
    assert len([o for o in owner_view["outstanding"] if o["document_id"] == inv["id"]]) == 1

    # only the new file is read; the other readings stay exactly as they were
    before = rows(c, "SELECT * FROM document_extractions WHERE document_id<>?", inv["id"])
    jobs = {j["id"] for j in c.queue.for_application(aid)}
    assert replace(c, aid, inv["id"], "invoice-fixed.pdf", pdf(FIXED)).status_code == 200
    make_worker(c).drain()
    assert len({j["id"] for j in c.queue.for_application(aid)} - jobs) == 1
    after = rows(c, "SELECT * FROM document_extractions")
    assert before and all(r in after for r in before)

    # the sum is no longer an open finding, the old version is kept, and the unverified items remain
    ws = workspace(c, aid)
    assert not [k for k in ws["checks"] if k["status"] == "discrepancy_found" and "9750" in str(k)]
    assert any(k["status"] == "not_verified" for k in ws["checks"])
    old = [v for d in ws["documents"] for v in d["previous_versions"]]
    assert [v["document_id"] for v in old] == [inv["id"]]

    # a person decides, once, with a reason; the owner is told and the case is closed
    body = decision_body(c, aid, h, "ESCALATE_HARD_FAIL", "The deed shows another firm's PAN.")
    decision = f"/api/officer/applications/{aid}/decision"
    assert c.post(decision, headers=h, json=body).status_code == 200
    assert c.post(decision, headers=h, json=body).status_code in (200, 409)
    assert len(rows(c, "SELECT 1 FROM decisions WHERE packet_id=?", aid)) == 1
    assert c.get("/api/manager/ops/audit", headers=c.manager).json()["chain"]["ok"]


@pytest.mark.parametrize("who", ["owner", "officer", "manager"])
def test_no_role_can_use_another_roles_screens(world, who):
    aid, _, _ = uploaded_case(world)
    doors = {
        "owner": "/api/owner/applications",
        "officer": f"/api/officer/cases/{aid}/workspace",
        "manager": "/api/manager/ops/overview",
    }
    for role, url in doors.items():
        if role != who:
            assert world.get(url, headers=getattr(world, who)).status_code in (403, 404), url
        assert world.get(url).status_code == 401
