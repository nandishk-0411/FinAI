"""Hindi and Gujarati papers through the same rules as English ones."""

import pytest
from tests.agentic.conftest import make_worker, new_case, world  # noqa: F401
from tests.agentic.test_backend_gaps import officer_of
from tests.ai.conftest import upload

from finai.ai.classify import classify
from finai.eval.synth_docs import make_doc

TYPES = ("pan_card", "gst_certificate", "udyam_registration", "bank_statement")
BILLS = {
    "hi": "कर चालान\nबिल संख्या: 45\nमालिक का नाम: कमला वरदराजन\nमात्रा: 35\nदर: 250\nकुल: 9750",
    "gu": "ટેક્સ ઇન્વોઇસ\nબિલ નંબર: 46\nમાલિકનું નામ: કમલા વરદરાજન\nજથ્થો: 35\nદર: 250\nકુલ: 9750",
}


@pytest.mark.parametrize("lang", ["en", "hi", "gu"])
@pytest.mark.parametrize("kind", TYPES)
def test_the_document_type_is_recognised(kind, lang):
    d = make_doc(kind, lang)
    text = "\n".join([*d.lines, *("  ".join(r) for r in d.table or [])])
    assert classify(text)[0] == kind


def test_a_paper_that_only_mentions_a_partnership_is_not_a_deed():
    text = "PAN extract\nholder type: Partnership Firm\npan: SYNTF0001R"
    assert classify(text)[0] != "partnership_deed"
    assert classify("Partnership Deed between the partners of the firm")[0] == "partnership_deed"


@pytest.mark.parametrize("lang", BILLS)
def test_a_wrong_total_is_found_in_hindi_and_gujarati(world, lang):  # noqa: F811
    aid = new_case(world)
    upload(world, aid, "bill.txt", BILLS[lang].encode(), ct="text/plain")
    make_worker(world).drain()
    h = officer_of(world, aid)
    world.svc.db.run(
        "UPDATE applications SET assigned_officer_id=? WHERE id=?",
        (world.get("/api/auth/profile", headers=h).json()["id"], aid),
    )
    ws = world.get(f"/api/officer/cases/{aid}/workspace", headers=h)
    assert ws.json()["documents"][0]["type"] == "tax_invoice"
    wrong = [c for c in ws.json()["checks"] if c["kind"] == "invoice_math"]
    assert wrong and wrong[0]["status"] == "discrepancy_found" and "8750" in wrong[0]["detail"]
    for name in ("कमला", "वरदराजन", "કમલા", "વરદરાજન"):
        assert name not in ws.text
