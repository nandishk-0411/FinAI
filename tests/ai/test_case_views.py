"""Owner and officer case APIs. Real SQLite, real pipeline worker (sample mode); no external calls."""

import io
import json

import pypdf
from tests.ai import synth
from tests.ai.agentic import assign, ready_case, uid
from tests.ai.conftest import make_worker, new_case, upload

from finai.ai import hooks


def test_owner_sees_only_own_cases(world):
    aid, *_ = ready_case(world)
    mine = world.get("/api/owner/applications", headers=world.owner).json()
    assert [a["application_id"] for a in mine] == [aid]
    assert world.get("/api/owner/applications", headers=world.owner2).json() == []
    for path in ("overview", "summary", "report", "chat"):
        assert (
            world.get(f"/api/owner/applications/{aid}/{path}", headers=world.owner2).status_code
            == 404
        )
    assert world.get("/api/owner/applications", headers=world.officer).status_code == 403
    assert (
        world.get(f"/api/owner/applications/{aid}/overview", headers=world.officer).status_code
        == 403
    )


def test_overview_stage_comes_from_real_records(world):
    aid = new_case(world)
    ov = lambda: world.get(f"/api/owner/applications/{aid}/overview", headers=world.owner).json()  # noqa: E731
    assert ov()["stage"] == "Received"
    upload(world, aid, "pan.pdf", synth.digital_pdf([synth.PAN_LINES]))
    assert ov()["stage"] == "Queued"
    make_worker(world).drain()
    o = ov()
    assert o["stage"] == "Officer Review" and o["progress_summary"]["mode"] == "deterministic"
    d = o["documents_detail"][0]
    assert d["status"]["label"] == "Readable and consistent"
    assert d["verification"] == "Not yet verified against an official source."
    assert "verified" not in d["status"]["label"].lower()


def test_owner_sees_officer_display_name_only(world):
    aid, *_ = ready_case(world)
    o = world.get(f"/api/owner/applications/{aid}/overview", headers=world.owner).json()
    assert o["assigned_officer"] == "Officer M. Officer"
    blob = json.dumps(o)
    assert "off@example.com" not in blob and uid(world, world.officer) not in blob


def test_unreadable_document_asks_for_replacement(world):
    aid = new_case(world)
    upload(world, aid, "scan.pdf", synth.scanned_pdf([["blurry"]]))
    make_worker(world).drain()
    o = world.get(f"/api/owner/applications/{aid}/overview", headers=world.owner).json()
    assert o["stage"] == "Additional Documents Required"
    assert o["documents_detail"][0]["needs_replacement"] is True
    assert o["outstanding"] and o["outstanding"][0]["kind"] == "replace_document"


def test_replacement_is_document_specific_and_hook_fires_once(world, monkeypatch):
    aid, g, p = ready_case(world)
    calls = []
    real = hooks.on_document_replaced
    monkeypatch.setattr(
        hooks, "on_document_replaced", lambda a, d, **kw: (calls.append((a, d)), real(a, d, **kw))
    )
    new = synth.digital_pdf([[*synth.PAN_LINES, "Note: clearer copy"]])
    r = world.post(
        f"/api/owner/applications/{aid}/documents/{p['id']}/replace",
        headers=world.owner,
        files={"file": ("pan2.pdf", new, "application/pdf")},
    )
    assert r.status_code == 200, r.text
    nid = r.json()["document_id"]
    assert calls == [(aid, nid)]
    ids = [d["id"] for d in world.svc.documents(aid)]
    assert g["id"] in ids and nid in ids and p["id"] not in ids
    assert [
        j["document_id"] for j in world.queue.for_application(aid) if j["status"] == "queued"
    ] == [nid]
    o = world.get(f"/api/owner/applications/{aid}/overview", headers=world.owner).json()
    assert o["stage"] == "Queued"
    nd = next(d for d in o["documents_detail"] if d["document_id"] == nid)
    assert nd["version"] == 2 and [h["version"] for h in nd["history"]] == [1, 2]
    assert nd["history"][0]["filename"] == "pan.pdf"
    assert o["replacement_history"][0]["filename"] == "pan.pdf"
    make_worker(world).drain()
    assert (
        world.get(f"/api/owner/applications/{aid}/overview", headers=world.owner).json()["stage"]
        == "Officer Review"
    )


def test_replacement_refuses_foreign_unknown_and_decided(world):
    aid, g, p = ready_case(world)
    other = new_case(world, world.owner2, "Other Traders")
    od = upload(world, other, "o.pdf", synth.digital_pdf([synth.PAN_LINES]), headers=world.owner2)
    f = {"file": ("x.pdf", synth.digital_pdf([synth.PAN_LINES, ["more"]]), "application/pdf")}
    url = lambda a, d: f"/api/owner/applications/{a}/documents/{d}/replace"  # noqa: E731
    assert world.post(url(aid, p["id"]), headers=world.owner2, files=f).status_code == 404
    assert (
        world.post(url(aid, od["id"]), headers=world.owner, files=f).status_code == 404
    )  # other app's doc
    assert world.post(url(aid, "doc-nope"), headers=world.owner, files=f).status_code == 404
    assert world.post(url(aid, p["id"]), headers=world.officer, files=f).status_code == 403
    world.svc.db.run("UPDATE applications SET status='decided' WHERE id=?", (aid,))
    assert world.post(url(aid, p["id"]), headers=world.owner, files=f).status_code == 409


def test_owner_chat_history_is_persisted_and_filtered(world):
    aid, *_ = ready_case(world)
    r = world.post(
        f"/api/owner/applications/{aid}/chat",
        headers=world.owner,
        json={"message": "What happens next?"},
    )
    assert r.status_code == 200, r.text
    log = world.get(f"/api/owner/applications/{aid}/chat", headers=world.owner).json()
    assert [m["sender_role"] for m in log] == ["owner", "assistant"]
    bad = world.post(
        f"/api/owner/applications/{aid}/chat",
        headers=world.owner,
        json={"message": "my aadhaar 2345 6789 0123"},
    )
    assert bad.status_code == 422


def test_officer_inbox_and_workspace_only_for_assigned(world):
    mine, *_ = ready_case(world)
    theirs, *_ = ready_case(world, name="Other Co")
    world.svc.db.run(
        "UPDATE applications SET assigned_officer_id='someone-else' WHERE id=?", (theirs,)
    )
    free = new_case(world, world.owner2, "Free Co")
    inbox = world.get("/api/officer/inbox", headers=world.officer).json()
    assert [c["application_id"] for c in inbox["cases"]] == [mine]
    assert inbox["workload"]["assigned_total"] == 1 and inbox["workload"]["pending_review"] == 1
    assert inbox["workload"]["unassigned_waiting_in_system"] >= 0
    ws = world.get(f"/api/officer/cases/{mine}/workspace", headers=world.officer)
    assert ws.status_code == 200, ws.text
    w = ws.json()
    assert w["ai_brief"]["human_review_required"] and w["evidence_references"]
    assert all(d["masked_view_url"].endswith("/masked") for d in w["documents"])
    for other in (
        theirs,
        free,
    ):  # another officer's case, and an unassigned case of another customer
        assert (
            world.get(f"/api/officer/cases/{other}/workspace", headers=world.officer).status_code
            == 404
        )
    assert (
        world.get(f"/api/officer/cases/{mine}/workspace", headers=world.manager).status_code == 403
    )
    assert world.get(f"/api/officer/cases/{mine}/workspace", headers=world.owner).status_code == 403
    assert world.get("/api/officer/inbox", headers=world.owner).status_code == 403


def test_masked_viewer_serves_only_redacted_derivative(world):
    lines = [
        "Goods and Services Tax Registration Certificate",
        "Owner Name: Rajesh Kumar",
        "Aadhaar: 2345 6789 0123",
        "Phone: 98765 43210",
        "Email: a.b@example.com",
        f"GSTIN: {synth.valid_gstin()}",
    ]
    aid = new_case(world)
    original = synth.digital_pdf([lines])
    d = upload(world, aid, "g.pdf", original)
    make_worker(world).drain()
    assign(world, aid, world.officer)
    r = world.get(f"/api/officer/cases/{aid}/documents/{d['id']}/masked", headers=world.officer)
    assert r.status_code == 200 and r.headers["x-masked-derivative"] == "1"
    assert r.content != original and r.headers["content-type"] == "application/pdf"
    assert pypdf.PdfReader(io.BytesIO(r.content)).pages[0].extract_text().strip() == ""
    for s in (b"Rajesh", b"2345", b"98765", b"example.com", b"Aadhaar"):
        assert s not in r.content
    # cached per document version, and the original endpoint is a different, audited route
    again = world.get(f"/api/officer/cases/{aid}/documents/{d['id']}/masked", headers=world.officer)
    assert again.content == r.content
    n = world.svc.db.run("SELECT COUNT(*) AS n FROM derivative_cache")[0]["n"]
    assert n == 1
    assert (
        world.get(
            f"/api/officer/cases/{aid}/documents/{d['id']}/masked", headers=world.manager
        ).status_code
        == 403
    )
    assert (
        world.get(
            f"/api/officer/cases/{aid}/documents/doc-zzz/masked", headers=world.officer
        ).status_code
        == 404
    )
    world.svc.db.run("UPDATE applications SET assigned_officer_id=NULL WHERE id=?", (aid,))
    assert (
        world.get(
            f"/api/officer/cases/{aid}/documents/{d['id']}/masked", headers=world.officer
        ).status_code
        == 404
    )


def test_a_document_with_an_illegible_field_is_never_called_readable(world):
    aid = new_case(world)
    upload(
        world,
        aid,
        "gst.pdf",
        synth.digital_pdf([[*synth.GST_LINES[:-1], "GSTIN: 29SYNTF0001R1Z[illegible]"]]),
    )
    make_worker(world).drain()
    o = world.get(f"/api/owner/applications/{aid}/overview", headers=world.owner).json()
    assert o["documents_detail"][0]["status"]["label"] == "Needs a clearer copy"


def test_consistency_is_not_claimed_before_the_cross_checks_have_run(world):
    aid = new_case(world)
    upload(world, aid, "pan.pdf", synth.digital_pdf([synth.PAN_LINES]))
    upload(world, aid, "gst.pdf", synth.digital_pdf([synth.GST_LINES]))
    make_worker(world).run_once()  # one file read, the other still queued: nothing compared yet
    o = world.get(f"/api/owner/applications/{aid}/overview", headers=world.owner).json()
    labels = [d["status"]["label"] for d in o["documents_detail"]]
    assert "Readable and consistent" not in labels, labels


def test_a_readable_but_unrecognised_file_is_not_blamed_on_the_owner(world):
    aid = new_case(world)
    upload(
        world,
        aid,
        "note.pdf",
        synth.digital_pdf([["Weekly canteen menu", "Monday rice and lentils"] * 3]),
    )
    make_worker(world).drain()
    o = world.get(f"/api/owner/applications/{aid}/overview", headers=world.owner).json()
    d = o["documents_detail"][0]
    assert d["status"]["label"] == "With the bank team for review", d["status"]
    assert d["needs_replacement"] is False


def test_the_replacement_step_is_not_ticked_when_it_never_happened(world):
    aid, *_ = ready_case(world)
    o = world.get(f"/api/owner/applications/{aid}/overview", headers=world.owner).json()
    assert o["stage"] == "Officer Review"
    reached = {s["name"]: s["reached"] for s in o["stages"]}
    assert reached["Investigation"] and not reached["Additional Documents Required"], reached
