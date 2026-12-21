"""Consolidated KYC report: officer view vs customer view, persistence, refresh on replacement."""

import json

import pytest
from tests.ai import synth
from tests.ai.agentic import Scripted, decided_case, ready_case
from tests.ai.conftest import make_worker

from finai.ai import report

mocked = pytest.mark.mocked_model
OFFICER_ONLY_KEYS = {
    "evidence_references",
    "document_checks",
    "discrepancies",
    "agent_recommendations",
    "provenance",
    "reading_limitations",
    "evidence",
    "evidence_ids",
    "sha256",
    "investigator",
    "decision_history",
    "provider",
    "model",
}


def keys(n, acc=None):
    acc = set() if acc is None else acc
    if isinstance(n, dict):
        for k, v in n.items():
            acc.add(k)
            keys(v, acc)
    elif isinstance(n, list):
        for v in n:
            keys(v, acc)
    return acc


def mismatch_case(world):
    """GST certificate and PAN card for different PANs, so the officer view has a discrepancy."""
    return ready_case(
        world,
        pan_lines=[
            "Permanent Account Number Card Income Tax Department",
            "PAN: ZZZZZ9999Z",
            "Name: Test Traders",
        ],
    )


def test_officer_report_is_full_and_evidence_linked(world):
    aid, g, p = mismatch_case(world)
    r = world.get(f"/api/officer/cases/{aid}/report", headers=world.officer)
    assert r.status_code == 200, r.text
    o = r.json()
    assert o["view"] == "officer" and o["status"] == "interim" and o["version"] == 1
    assert {d["document_id"] for d in o["documents"]} == {g["id"], p["id"]}
    assert o["verification"]["externally_verified"] is False
    gst = [u for u in o["verification"]["unverified_items"] if u["field"] == "gstin"]
    assert gst and gst[0]["status"] == "format_checked" and "not confirmed" in gst[0]["statement"]
    assert any(
        s["source"] == "GSTN portal" and not s["performed"] for s in o["verification"]["sources"]
    )
    assert (
        o["evidence_references"]
        and o["reading_limitations"][0]["pages"][0]["method"] == "text_layer"
    )
    assert o["narrative"]["mode"] in ("deterministic", "unavailable")
    assert (
        o["provenance"]["pipeline_version"]
        and o["assigned_officer"]["display_name"] == "Officer M. Officer"
    )
    assert o["agent_recommendations"]["human_review_required"] is True


def test_customer_view_leaks_no_officer_only_fields(world):
    aid, g, p = mismatch_case(world)
    off = world.get(f"/api/officer/cases/{aid}/report", headers=world.officer).json()
    assert off["discrepancies"], "fixture must produce a discrepancy for this test to mean anything"
    cust = world.get(f"/api/owner/applications/{aid}/report", headers=world.owner)
    assert cust.status_code == 200, cust.text
    c = cust.json()
    assert c["view"] == "customer"
    assert not (keys(c) & OFFICER_ONLY_KEYS)
    blob = json.dumps(c).lower()
    for secret in [x["detail"].lower() for x in off["discrepancies"]] + [
        off["narrative"]["text"].lower(),
        "format_checked",
        "discrepan",
        "investigator",
        "risk",
        "synthetic",
        "zzzzz9999z",
        off["provenance"]["pipeline_version"],
        "scripted",
        "off@example.com",
    ]:
        assert secret not in blob, secret
    for e in off["evidence_references"]:
        assert e["evidence_id"].lower() not in blob
    assert all("verified" not in d["check_outcome"]["label"].lower() for d in c["documents"])
    assert c["final_summary"]["available"] is False
    assert (
        world.get(f"/api/owner/applications/{aid}/report", headers=world.owner2).status_code == 404
    )
    assert world.get(f"/api/officer/cases/{aid}/report", headers=world.owner).status_code == 403


def test_report_persisted_at_decision_and_customer_gets_final_summary(world):
    aid, *_ = ready_case(world)
    decided_case(world, aid, "APPROVE")
    row = world.svc.db.run("SELECT * FROM kyc_reports WHERE application_id=?", (aid,))
    assert row and row[-1]["status"] == "final" and row[-1]["final_decision"] == "APPROVE"
    o = world.get(f"/api/officer/cases/{aid}/report", headers=world.officer).json()
    assert o["decision"]["outcome"] == "APPROVE" and o["status"] == "final"
    c = world.get(f"/api/owner/applications/{aid}/report", headers=world.owner).json()
    fs = c["final_summary"]
    assert (
        fs["available"] and fs["outcome"] == "APPROVE" and fs["reviewed_by"] == "Officer M. Officer"
    )
    assert "Reviewed the documents carefully" not in json.dumps(
        c
    )  # the officer's reason stays internal
    s = world.get(f"/api/owner/applications/{aid}/summary", headers=world.owner).json()
    assert s["available"] and s["next_steps"]
    assert (
        world.get(f"/api/owner/applications/{aid}/overview", headers=world.owner).json()["stage"]
        == "Completed"
    )


def test_report_refreshes_when_a_document_is_replaced(world):
    aid, g, p = ready_case(world)
    v1 = world.get(f"/api/officer/cases/{aid}/report", headers=world.officer).json()
    again = world.get(f"/api/officer/cases/{aid}/report", headers=world.officer).json()
    assert again["version"] == v1["version"]  # unchanged facts: no new version
    r = world.post(
        f"/api/owner/applications/{aid}/documents/{p['id']}/replace",
        headers=world.owner,
        files={
            "file": ("pan2.pdf", synth.digital_pdf([[*synth.PAN_LINES, "x"]]), "application/pdf")
        },
    )
    assert r.status_code == 200
    n = world.svc.db.run("SELECT COUNT(*) AS n FROM kyc_reports WHERE application_id=?", (aid,))[0][
        "n"
    ]
    assert n >= 2  # refreshed by the replacement itself
    make_worker(world).drain()
    v2 = world.get(f"/api/officer/cases/{aid}/report", headers=world.officer).json()
    assert v2["version"] > v1["version"]
    assert v2["replacement_history"][0]["old_filename"] == "pan.pdf"
    assert any(i["kind"] == "document_replaced" for i in v2["issues"]["resolved"])
    assert any(d["previous_versions"] for d in v2["documents"])
    forced = world.post(f"/api/officer/cases/{aid}/report/refresh", headers=world.officer)
    assert forced.status_code == 200 and forced.json()["version"] > v2["version"]


@mocked
def test_model_narrative_is_labelled_and_validated(world):
    aid, *_ = ready_case(world)
    facts_args = (world.svc, world.queue, aid)
    ok = report.build_report(
        *facts_args,
        transport=Scripted({"text": "Two documents were read; nothing is verified externally."}),
    )
    assert (
        ok["officer"]["narrative"]["mode"] == "local"
        and ok["officer"]["narrative"]["model"] == "mock-1"
    )
    bad = report.build_report(
        *facts_args, transport=Scripted({"text": "This is approved and officially verified."})
    )
    assert bad["officer"]["narrative"]["mode"] == "unavailable"
    assert "approved" not in bad["officer"]["narrative"]["text"]
