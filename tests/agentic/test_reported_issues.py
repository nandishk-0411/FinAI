"""One regression test per problem found in manual testing of the portals."""

import json
import re

import pytest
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
from tests.ai.agentic import Scripted, decision_body, ready_case
from tests.ai.conftest import make_worker, upload
from tests.ai.test_demo_fixes import Model
from tests.ai.test_investigator import Fake, good
from tests.ai.test_investigator import case as investigator_case

from finai.agents.decision import TransportDecisionClient
from finai.ai import masked_view
from finai.ai.case_status import officer_display_name
from finai.ai.investigator import investigate


def overview(c, aid):
    r = c.get(f"/api/owner/applications/{aid}/overview", headers=c.owner)
    assert r.status_code == 200, r.text
    return r.json()


def test_invoice_is_named_and_not_left_as_being_identified(world):
    aid, inv = case_with_invoice(world, INV_GOOD)
    doc = next(d for d in overview(world, aid)["documents_detail"] if d["document_id"] == inv["id"])
    assert "invoice" in str(doc).lower().replace("invoice.pdf", "")
    assert "being identified" not in str(doc)


def test_replacing_one_file_does_not_read_the_others_again(world):
    aid, inv = case_with_invoice(world, INV_BAD)
    before = {j["document_id"]: j["id"] for j in world.queue.for_application(aid)}
    assert replace(world, aid, inv["id"], "invoice2.pdf", pdf(INV_GOOD)).status_code == 200
    new = [j for j in world.queue.for_application(aid) if j["id"] not in before.values()]
    assert len(new) == 1 and new[0]["document_id"] not in before


def test_a_finding_about_a_replaced_file_is_not_shown_while_the_new_copy_waits(world):
    aid, inv = case_with_invoice(world, INV_BAD)
    found = lambda: [
        c for c in workspace(world, aid)["checks"] if c["status"] == "discrepancy_found"
    ]  # noqa: E731
    assert any(e.startswith(inv["id"]) for c in found() for e in c["evidence_ids"])
    assert (
        replace(world, aid, inv["id"], "invoice2.pdf", pdf(INV_BAD + ["Copy: 2"])).status_code
        == 200
    )
    assert not [c for c in found() if any(e.startswith(inv["id"]) for e in c["evidence_ids"])]
    make_worker(world).drain()  # the new copy has the same fault, so the finding comes back
    assert any(c["evidence_ids"] for c in found())


def test_the_same_rescan_request_clicked_twice_is_recorded_once(world):
    aid, _ = case_with_invoice(world, INV_BAD)
    h = officer_of(world, aid)
    body = {"decision": "REQUEST_RESCAN", "reason": "Please send a readable invoice."}
    url = f"/api/officer/applications/{aid}/decision"
    assert world.post(url, headers=h, json=body).status_code == 200
    assert world.post(url, headers=h, json=body).json()["duplicate"] is True
    n = world.svc.db.run("SELECT COUNT(*) AS n FROM decisions WHERE packet_id=?", (aid,))[0]["n"]
    assert n == 1


def test_the_same_decision_clicked_twice_is_recorded_once(world):
    aid, _ = case_with_invoice(world, INV_GOOD)
    h = officer_of(world, aid)
    body = decision_body(world, aid, h, "APPROVE", "Reviewed against the documents.")
    url = f"/api/officer/applications/{aid}/decision"
    first = world.post(url, headers=h, json=body)
    again = world.post(url, headers=h, json=body)
    assert first.status_code == 200, first.text
    assert again.status_code == 409 and "already been decided" in again.text
    n = world.svc.db.run("SELECT COUNT(*) AS n FROM decisions WHERE packet_id=?", (aid,))[0]["n"]
    assert n == 1
    assert (
        decide(world, aid, "ESCALATE_HARD_FAIL").status_code == 409
    )  # a different one is still refused


def test_a_decided_case_takes_no_more_files(world):
    aid, inv = case_with_invoice(world, INV_GOOD)
    assert decide(world, aid).status_code == 200
    r = replace(world, aid, inv["id"], "late.pdf", pdf(INV_BAD))
    assert r.status_code in (409, 422)
    r = world.post(
        f"/api/applications/{aid}/documents",
        headers=world.owner,
        files={"file": ("late.pdf", pdf(INV_BAD), "application/pdf")},
    )
    assert r.status_code in (409, 422)
    assert overview(world, aid)["final_summary"]["available"] is True


def test_business_type_is_asked_once_and_drives_the_missing_documents(world):
    r = world.post(
        "/api/applications",
        headers=world.owner,
        json={
            "business_name": "Test Traders",
            "journey_type": "full_onboarding",
            "entity_type": "partnership",
        },
    )
    assert r.status_code == 200, r.text
    assert world.svc.row(r.json()["id"])["entity_type"] == "partnership"
    bad = world.post(
        "/api/applications",
        headers=world.owner,
        json={
            "business_name": "Test Traders",
            "journey_type": "full_onboarding",
            "entity_type": "bank branch",
        },
    )
    assert bad.status_code == 422


def test_activity_does_not_repeat_the_same_line_for_one_file(world):
    aid, _ = case_with_invoice(world, INV_GOOD)
    last = {}
    for e in overview(world, aid)["timeline"]:
        assert last.get(e["document_id"]) != e["detail"]
        last[e["document_id"]] = e["detail"]


def test_officer_request_reaches_the_owner_with_the_file_and_the_reason(world):
    aid, inv = case_with_invoice(world, INV_BAD)
    h = officer_of(world, aid)
    url = f"/api/officer/cases/{aid}/documents/{inv['id']}/request-replacement"
    body = {"reason": "The total does not match quantity times rate."}
    assert world.post(url, headers=h, json=body).status_code == 200
    assert world.post(url, headers=h, json=body).json()["duplicate"] is True
    need = overview(world, aid)["outstanding"]
    mine = [o for o in need if o["document_id"] == inv["id"]]
    assert len(mine) == 1 and mine[0]["blocking"]
    asked = workspace(world, aid)["document_replacement_requests"]
    assert [(a["status"], a["reason"]) for a in asked] == [("pending", body["reason"])]
    assert replace(world, aid, inv["id"], "invoice2.pdf", pdf(INV_GOOD)).status_code == 200
    make_worker(world).drain()
    assert workspace(world, aid)["document_replacement_requests"][0]["status"] == "replaced"


def test_copilot_lists_what_is_still_not_verified(world):
    aid, *_ = ready_case(world)
    world.app.state.case_transport = None
    pending = [c for c in workspace_checks(world, aid) if c["status"] == "not_verified"]
    r = world.post(
        f"/api/officer/cases/{aid}/copilot",
        headers=world.officer,
        json={"message": "List the discrepancies"},
    ).json()
    assert pending and "Still not verified" in r["answer"]


def workspace_checks(c, aid):
    import json

    row = c.svc.db.run("SELECT checks_json FROM ai_case_results WHERE application_id=?", (aid,))
    return json.loads(row[0]["checks_json"])


def test_missing_documents_must_be_acknowledged_before_approval(world):
    """Found in the live run: the type chosen by the owner reached the checks but not the gate."""
    r = world.post(
        "/api/applications",
        headers=world.owner,
        json={
            "business_name": "Test Traders",
            "journey_type": "full_onboarding",
            "entity_type": "proprietorship",
        },
    )
    aid = r.json()["id"]
    upload(world, aid, "invoice.pdf", pdf(INV_GOOD))
    make_worker(world).drain()
    h = officer_of(world, aid)
    world.post(f"/api/applications/{aid}/analyze", headers=h)
    body = decision_body(world, aid, h, "APPROVE", "Reviewed against the documents.")
    assert any(c.startswith("document_completeness") for c in body["acknowledged"])
    url = f"/api/officer/applications/{aid}/decision"
    assert world.post(url, headers=h, json=body | {"acknowledged": []}).status_code == 409
    assert world.post(url, headers=h, json=body).status_code == 200
    seen = world.svc.db.run("SELECT action FROM audit_log WHERE action='decision.exception'")
    assert len(seen) == 1


# ---- wording, names, counts: found in the live run of 22 December ------------------------------
RAW = re.compile(r"CASE_\d|\b(?:pan_card|gst_certificate|bank_statement|tax_invoice)\b")


def deed_case(c, *, worker=None):
    """A partnership with only an invoice, so three required papers are missing."""
    r = c.post(
        "/api/applications",
        headers=c.owner,
        json={
            "business_name": "Test Traders",
            "journey_type": "full_onboarding",
            "entity_type": "partnership",
        },
    )
    aid = r.json()["id"]
    inv = upload(c, aid, "bill.pdf", pdf(INV_BAD))
    (worker or make_worker(c)).drain()
    return aid, inv


def test_brief_and_checks_use_plain_words_even_when_the_model_does_not(world):
    said = {
        "summary": "CASE_1 is missing pan_card and gst_certificate. See partnership_deed.pdf (E1).",
        "findings": [
            {"statement": "The tax_invoice total is wrong.", "evidence": ["E1"], "severity": "high"}
        ],
        "missing_information": ["bank_statement"],
        "recommended_next_action": "request_documents",
        "uncertainty": "low",
        "uncertainty_notes": "PERSON_A was not checked.",
    }
    model = Scripted(said)
    aid, _ = deed_case(world, worker=make_worker(world, sample_mode=False, transport=model))
    assert model.seen and "CASE_1" not in model.seen[0]
    w = workspace(world, aid)
    inv = w["ai_brief"]["investigator"]
    assert inv["summary"] == (
        "This case is missing PAN card and GST certificate. See partnership_deed.pdf."
    )
    assert inv["findings"][0]["statement"] == "The tax invoice total is wrong."
    assert inv["uncertainty_notes"] == "Person A was not checked."
    shown = [w["ai_brief"]["follow_up_questions"], w["ai_brief"]["missing_evidence"]]
    shown += [inv["missing_information"], [c["detail"] for c in w["checks"]]]
    shown += [[b["text"] for b in w["approval"]["blockers"]]]
    assert "PAN card" in str(shown) and not RAW.search(str(shown)), shown
    assert "Please explain: Missing" not in str(shown)


def test_copilot_answers_use_plain_words(world):
    aid, _ = deed_case(world)
    world.app.state.case_transport = None
    for q in ("List the discrepancies and what is missing", "summarise", "total"):
        a = world.post(
            f"/api/officer/cases/{aid}/copilot", headers=officer_of(world, aid), json={"message": q}
        ).json()["answer"]
        assert not RAW.search(a) and "request_documents" not in a, a


def test_masked_values_are_never_reported_as_the_same_person():
    gate, ev, al, checks = investigator_case()
    ev.items[0].text, ev.items[1].text = "[partner_1 masked]", "[partner_2 masked]"
    answer = good()
    answer["findings"].append(
        {"statement": "Both partners have the same name.", "evidence": ["E1", "E2"]}
    )
    answer["discrepancies"] = [{"description": "Duplicate partner names.", "evidence": ["E2"]}]
    out = investigate(gate, ev, al, checks, [], Fake(answer), allow_external=True).report
    assert [f.statement for f in out.findings] == [good()["findings"][0]["statement"]]
    assert out.discrepancies == []


def test_an_officer_name_does_not_repeat_the_role():
    assert officer_display_name("Demo Officer") == "Officer Demo"
    assert officer_display_name("Demo Credit Officer") == "Officer Demo"
    assert officer_display_name("Officer") == "Your KYC Officer"
    assert officer_display_name("Anita Sharma") == "Officer A. Sharma"


def row_of(c, aid, doc_id):
    return next(d for d in overview(c, aid)["documents_detail"] if d["document_id"] == doc_id)


def test_a_replacement_says_what_it_replaces_until_it_is_read(world):
    aid, inv = case_with_invoice(world, INV_BAD)
    new = replace(world, aid, inv["id"], "invoice2.pdf", pdf(INV_GOOD)).json()["id"]
    assert row_of(world, aid, new)["type_label"] == "Replacement for your tax invoice"
    msgs = world.get(f"/api/owner/applications/{aid}/chat", headers=world.owner).json()
    assert "tax invoice" in msgs[-1]["body"] and "document number" not in msgs[-1]["body"]
    make_worker(world).drain()
    assert row_of(world, aid, new)["type_label"] == "Tax invoice"


def test_a_read_file_never_says_its_type_is_still_being_found(world):
    aid, _ = case_with_invoice(world, INV_GOOD)
    odd = upload(world, aid, "odd.pdf", pdf(["Shopping list for the week", "Rice and lentils"]))
    assert row_of(world, aid, odd["id"])["type_label"] == "Type shown once it is read"
    make_worker(world).drain()
    assert row_of(world, aid, odd["id"])["type_label"] == "Type not recognised"
    # read by the older check, or failed before an extraction was stored
    world.svc.db.run("DELETE FROM document_extractions WHERE document_id=?", (odd["id"],))
    assert row_of(world, aid, odd["id"])["type_label"] == "Type not recognised"


def test_required_documents_are_required_and_nothing_is_asked_after_a_decision(world):
    aid, inv = deed_case(world)
    need = overview(world, aid)["outstanding"]
    papers = [o for o in need if o["kind"] == "provide_document"]
    assert len(papers) == 4 and all(o["blocking"] for o in papers)
    h = officer_of(world, aid)
    url = f"/api/officer/cases/{aid}/documents/{inv['id']}/request-replacement"
    assert world.post(url, headers=h, json={"reason": "The total is wrong."}).status_code == 200
    assert decide(world, aid, "ESCALATE_HARD_FAIL").status_code == 200
    rep = world.get(f"/api/owner/applications/{aid}/report", headers=world.owner).json()
    assert rep["status"] == "interim"  # a manager has it: the case is not over

    aid, inv = case_with_invoice(world, INV_GOOD)
    url = f"/api/officer/cases/{aid}/documents/{inv['id']}/request-replacement"
    h = officer_of(world, aid)
    assert world.post(url, headers=h, json={"reason": "The total is wrong."}).status_code == 200
    assert decide(world, aid).status_code == 200
    o = overview(world, aid)
    assert o["outstanding"] == []
    rep = world.get(f"/api/owner/applications/{aid}/report", headers=world.owner).json()
    assert rep["outstanding_requirements"] == [] and rep["status"] == "final"
    assert not any(d["needs_replacement"] for d in rep["documents"])
    assert "makes the final decision" not in rep["summary"]["text"]


def ask_owner_bot(c, aid, text):
    c.svc.live_decider = TransportDecisionClient(Model(json.dumps({"text": text, "citations": []})))
    r = c.post(
        f"/api/owner/applications/{aid}/chat",
        headers=c.owner,
        json={"message": "What do you still need from me?"},
    )
    return r.json()["reply"]["body"]


def test_the_owner_chatbot_keeps_a_correct_answer_in_its_own_words(world):
    aid, inv = deed_case(world)
    h = officer_of(world, aid)
    url = f"/api/officer/cases/{aid}/documents/{inv['id']}/request-replacement"
    assert world.post(url, headers=h, json={"reason": "The total is wrong."}).status_code == 200
    full = (
        "Please send a corrected tax invoice, your PAN card, GST certificate, "
        "partnership deed and bank statement."
    )
    assert ask_owner_bot(world, aid, full) == full
    part = "Please send a corrected tax invoice and your PAN card."
    got = ask_owner_bot(world, aid, part)
    assert got.startswith(part) and "bank statement" in got and got.count("PAN card") == 1
    denied = ask_owner_bot(world, aid, "You are all set, nothing more is needed.")
    assert "nothing more" not in denied and "bill.pdf" in denied and "PAN card" in denied


def test_manager_exceptions_and_officer_flags_ignore_replaced_and_closed_files(world):
    aid, _ = case_with_invoice(world, INV_GOOD)
    scan = upload(world, aid, "bad.pdf", b"%PDF-1.4\n not really a pdf")
    make_worker(world).drain()

    def figures():
        r = world.get("/api/manager/ops/overview", headers=world.manager).json()
        return [e for e in r["exceptions"] if e["type"].startswith("job_")]

    assert [e["application_id"] for e in figures()] == [aid]
    assert workspace(world, aid)["flags"]["failed_jobs"] == 1
    assert replace(world, aid, scan["id"], "ok.pdf", pdf(INV_GOOD[:3])).status_code == 200
    make_worker(world).drain()
    assert figures() == [] and workspace(world, aid)["flags"]["failed_jobs"] == 0


def test_manager_figures_match_the_stored_records(world):
    aid, _ = case_with_invoice(world, INV_GOOD)
    case_with_invoice(world, INV_BAD)
    assert decide(world, aid).status_code == 200
    m = world.get("/api/manager/ops/overview", headers=world.manager).json()

    def n(sql):
        return world.svc.db.run(f"SELECT COUNT(*) AS n FROM {sql}")[0]["n"]

    assert m["cases"]["total"] == n("applications") == 2
    assert m["cases"]["completed"] == n("applications WHERE status='decided'") == 1
    assert sum(m["jobs"]["by_status"].values()) == n("processing_jobs") == 6
    assert m["jobs"]["processing_seconds"]["count"] == n("processing_jobs WHERE status='succeeded'")
    assert sum(m["supervisor"]["actions_by_mode"].values()) == n(
        "agent_actions WHERE status<>'rejected'"
    )
    assert sum(o["open_cases"] for o in m["officers"]) == n(
        "applications WHERE assigned_officer_id IS NOT NULL AND status<>'decided'"
    )


def test_officer_can_open_the_masked_copy_of_an_earlier_version(world):
    named = [*INV_BAD, "Proprietor: Kamala Example"]
    aid, inv = case_with_invoice(world, named)
    assert replace(world, aid, inv["id"], "invoice2.pdf", pdf(INV_GOOD)).status_code == 200
    make_worker(world).drain()
    docs = workspace(world, aid)["documents"]
    old = next(d for d in docs if d["previous_versions"])["previous_versions"][0]
    seen = []
    real = masked_view.make_derivative
    masked_view.make_derivative = lambda *a, **k: seen.append(k["forbidden"]) or real(*a, **k)
    try:
        url = f"/api/officer/cases/{aid}/documents/{old['document_id']}/masked"
        r = world.get(url, headers=officer_of(world, aid))
    finally:
        masked_view.make_derivative = real
    assert r.status_code == 200 and r.headers["X-Masked-Derivative"] == "1"
    assert seen and seen[0], "the earlier version's own fields must drive its masking"
    other = world.officer2 if officer_of(world, aid) is world.officer else world.officer
    assert world.get(url, headers=other).status_code == 404


def test_visit_memory_never_says_all_passed_when_a_check_found_a_problem(world):
    aid, _ = case_with_invoice(world, INV_BAD)
    r = world.post(f"/api/applications/{aid}/analyze", headers=officer_of(world, aid))
    assert r.status_code == 200, r.text
    key = world.svc.row(aid)["business_key"]
    notes = [m["text"] for m in world.svc.memory.all_for(key) if m["source_type"] == "analysis"]
    assert notes and "All checks passed" not in notes[-1]
    assert "Quantity x rate" in notes[-1]


def test_chatbot_answer_that_says_invoice_covers_the_tax_invoice():
    from finai.applications import mentions

    need = {"ref": "d1", "file": "bill_7.png", "kind": "tax_invoice", "text": "bill_7.png: clearer"}
    assert mentions("We need a clearer copy of your invoice.", need, [need])
    assert not mentions("We need your PAN card.", need, [need])


@pytest.mark.parametrize(
    "answer",
    [
        "Your GST certificate is not required.",
        "The GST certificate isn't needed. Your PAN card is clear.",
        "You don't need a GST certificate.",
        "A GST certificate is optional.",
    ],
)
def test_denying_a_required_document_does_not_count_as_naming_it(answer):
    from finai.applications import mentions

    need = {"file": "", "kind": "gst_certificate", "text": "Please provide your GST certificate."}
    assert not mentions(answer, need, [need])
    assert mentions("Please send your GST certificate.", need, [need])


def test_denials_with_short_forms_are_recognised():
    from finai.applications import DENIES_NEED

    assert DENIES_NEED.search("You don't need to send anything.")
    assert DENIES_NEED.search("You don\u2019t need to send anything.")


def test_only_same_person_claims_about_hidden_names_are_dropped():
    from finai.ai.investigator import _SAME_PERSON

    assert _SAME_PERSON.search("Both partners have the same name.")
    assert not _SAME_PERSON.search(
        "The partnership deed and the GST certificate do not show the same address."
    )
