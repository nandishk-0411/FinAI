"""An officer's correction of a misread value: what it may change, and what it may never do."""

import json

import pytest
from tests.agentic.conftest import make_worker
from tests.agentic.test_backend_gaps import (
    INV_BAD,
    INV_GOOD,
    case_with_invoice,
    decide,
    officer_of,
    pdf,
    replace,
    workspace,
)
from tests.ai.agentic import decision_body


def as_scan(world, doc_id):
    """Marks a stored reading as OCR, as a scanned file would be, without loading the OCR models."""
    row = world.svc.db.run(
        "SELECT id, result_json FROM document_extractions WHERE document_id=?", (doc_id,)
    )[0]
    data = json.loads(row["result_json"])
    for f in data["fields"]:
        f["method"] = "ocr"
    world.svc.db.run(
        "UPDATE document_extractions SET result_json=? WHERE id=?", (json.dumps(data), row["id"])
    )


def field(world, aid, name):
    docs = world.get(f"/api/officer/applications/{aid}/ai", headers=officer_of(world, aid)).json()
    return next(
        (d["document_id"], f) for d in docs["documents"] for f in d["fields"] if f["name"] == name
    )


def correct(world, aid, name, value, headers=None):
    doc, f = field(world, aid, name)
    return world.post(
        f"/api/officer/applications/{aid}/ai/corrections",
        headers=headers or officer_of(world, aid),
        json={
            "document_id": doc,
            "evidence_id": f["evidence_id"],
            "corrected_value": value,
            "reason": "Compared with the original scan.",
        },
    )


def open_case(world, scanned=True):
    aid, inv = case_with_invoice(world, INV_BAD)
    if scanned:
        as_scan(world, inv["id"])
        # a scan leaves the older text reader without figures, so it reports no failed sum
        world.svc.db.run(
            "UPDATE agent_runs SET smart_checker_json=NULL WHERE application_id=?", (aid,)
        )
    return aid, inv


def codes(world, aid):
    return {b["code"]: b["severity"] for b in workspace(world, aid)["approval"]["blockers"]}


def test_a_corrected_misreading_must_still_be_acknowledged(world):
    aid, _ = open_case(world)
    assert codes(world, aid)["invoice_math:1"] == "hard"
    r = correct(world, aid, "total", "1000")
    assert r.status_code == 200 and r.json()["applies_to_checks"] is True, r.text
    found = codes(world, aid)
    assert "invoice_math:1" not in found and found["corrected:invoice_math:1"] == "exception"
    shown = [c for c in workspace(world, aid)["checks"] if c["kind"] == "invoice_math"]
    assert shown[0]["status"] == "information_matched" and "officer's correction" in str(shown)
    h, url = officer_of(world, aid), f"/api/officer/applications/{aid}/decision"
    body = decision_body(world, aid, h, "APPROVE", "The scan was misread; the paper says 1000.")
    silent = body | {"acknowledged": [c for c in body["acknowledged"] if "corrected" not in c]}
    assert world.post(url, headers=h, json=silent).status_code == 409
    assert world.post(url, headers=h, json=body).status_code == 200


def test_the_text_of_a_digital_file_cannot_be_corrected_away(world):
    aid, _ = open_case(world, scanned=False)
    r = correct(world, aid, "total", "1000")
    assert r.status_code == 200 and r.json()["applies_to_checks"] is False
    assert codes(world, aid)["invoice_math:1"] == "hard"
    assert decide(world, aid).status_code == 409


def test_a_pan_disagreement_stays_blocked_whatever_is_typed(world):
    aid, inv = open_case(world)
    for d in world.svc.documents(aid):
        as_scan(world, d["id"])
    doc, f = field(world, aid, "pan")
    row = world.svc.db.run(
        "SELECT id, result_json FROM document_extractions WHERE document_id=?", (doc,)
    )[0]
    text = row["result_json"].replace("ABCDE1234F", "SYNTF1978R")
    world.svc.db.run("UPDATE document_extractions SET result_json=? WHERE id=?", (text, row["id"]))
    assert "gstin_pan_match:1" in codes(world, aid)
    assert correct(world, aid, "pan", "ABCDE1234F").status_code == 200
    assert codes(world, aid)["corrected_identity:gstin_pan_match"] == "hard"
    assert decide(world, aid).status_code == 409


def test_a_correction_that_makes_a_sum_wrong_blocks_approval(world):
    aid, inv = case_with_invoice(world, INV_GOOD)
    as_scan(world, inv["id"])
    assert correct(world, aid, "total", "9999").status_code == 200
    assert codes(world, aid)["invoice_math:1"] == "hard"


def test_the_same_correction_twice_is_recorded_once_and_the_reading_is_kept(world):
    aid, inv = open_case(world)
    assert correct(world, aid, "total", "1000").json()["duplicate"] is False
    assert correct(world, aid, "total", "1000").json()["duplicate"] is True
    rows = world.svc.db.run("SELECT * FROM field_corrections WHERE application_id=?", (aid,))
    assert len(rows) == 1 and rows[0]["original_value"] == "1500"
    assert field(world, aid, "total")[1]["observed"] == "1500"


@pytest.mark.parametrize("who", ["owner", "other", "manager"])
def test_only_the_assigned_officer_can_correct(world, who):
    aid, _ = open_case(world)
    mine = officer_of(world, aid)
    other = world.officer2 if mine is world.officer else world.officer
    h = {"owner": world.owner, "other": other, "manager": world.manager}[who]
    assert correct(world, aid, "total", "1000", headers=h).status_code in (403, 404)
    assert not world.svc.db.run("SELECT 1 FROM field_corrections")


def test_a_correction_goes_with_the_replaced_file_and_never_to_the_new_one(world):
    aid, inv = open_case(world)
    assert correct(world, aid, "total", "1000").status_code == 200
    assert (
        replace(world, aid, inv["id"], "again.pdf", pdf([*INV_BAD[:-1], "Total: 1600"])).status_code
        == 200
    )
    make_worker(world).drain()
    found = codes(world, aid)
    assert found["invoice_math:1"] == "hard" and not [c for c in found if "corrected" in c]


def test_the_worker_uses_the_correction_when_the_case_is_run_again(world):
    aid, _ = open_case(world)
    assert correct(world, aid, "total", "1000").status_code == 200
    h = officer_of(world, aid)
    assert world.post(f"/api/officer/applications/{aid}/ai/rerun", headers=h).status_code == 200
    make_worker(world).drain()
    math = [c for c in workspace(world, aid)["checks"] if c["kind"] == "invoice_math"]
    assert math and math[0]["status"] in ("information_matched", "discrepancy_found")


def test_any_finding_a_correction_removes_must_be_acknowledged(world):
    licence = ["Shop Act Licence", "Valid To: 01/02/2020", "Signature of owner"]
    aid, inv = case_with_invoice(world, licence)
    as_scan(world, inv["id"])
    assert "licence_expiry:1" in codes(world, aid)
    assert correct(world, aid, "valid_to", "01/02/2099").status_code == 200
    found = codes(world, aid)
    assert "licence_expiry:1" not in found
    assert found["corrected:licence_expiry:1"] == "exception"


def test_a_sum_approved_through_a_correction_is_remembered_next_time(world):
    from finai.ai import visits

    aid, _ = open_case(world)
    assert correct(world, aid, "total", "1000").status_code == 200
    h = officer_of(world, aid)
    body = decision_body(world, aid, h, "APPROVE", "The scan was misread; the paper says 1000.")
    url = f"/api/officer/applications/{aid}/decision"
    assert world.post(url, headers=h, json=body).status_code == 200
    past = visits.earlier(world.svc, world.svc.row(aid)["business_key"], "another case")
    assert any(
        f["kind"] == "invoice_math" and "corrected" in f["detail"] for f in past[0]["findings"]
    )
