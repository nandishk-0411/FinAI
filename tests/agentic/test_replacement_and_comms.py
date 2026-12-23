import pytest
from tests.agentic.conftest import FakeModel, actions, make_worker, synth, uploaded_case
from tests.ai.conftest import new_case

from finai.ai import communication as comm
from finai.ai import worker as worker_mod


def replace(world, aid, doc_id, name, data, headers=None):
    return world.post(
        f"/api/applications/{aid}/documents/{doc_id}/replace",
        headers=headers or world.owner,
        files={"file": (name, data, "application/pdf")},
    )


def test_replacing_one_document_reruns_only_that_document_and_case_level_stages(world, monkeypatch):
    aid, gst, pan = uploaded_case(world)
    make_worker(world).drain()
    assert world.sup.run_row(aid)["status"] == "completed"
    officer_id = world.svc.row(aid)["assigned_officer_id"]
    case_before = world.svc.db.run(
        "SELECT updated_at FROM ai_case_results WHERE application_id=?", (aid,)
    )[0]
    jobs_before = {j["document_id"]: j["id"] for j in world.queue.for_application(aid)}

    reads = []
    real = worker_mod.read_document

    def counting(name, data, **kw):
        reads.append(kw["document_id"])
        return real(name, data, **kw)

    monkeypatch.setattr(worker_mod, "read_document", counting)

    new_pan = synth.digital_pdf([[*synth.PAN_LINES, "Father: Replaced Copy"]])
    r = replace(world, aid, pan["id"], "pan2.pdf", new_pan)
    assert r.status_code == 200, r.text
    new_id = r.json()["id"]
    assert r.json()["version"] == 2 and r.json()["replaces"] == pan["id"]

    # old version preserved, marked superseded; extractions superseded; case results stale
    old = world.svc.doc_row(pan["id"])
    assert old["superseded_at"] and world.svc.storage.get(
        old["owner_user_id"], aid, f"{old['id']}_pan.pdf"
    )
    vs = world.svc.db.run(
        "SELECT version,status FROM document_versions WHERE logical_id=? ORDER BY version",
        (pan["id"],),
    )
    assert [(v["version"], v["status"]) for v in vs] == [(1, "superseded"), (2, "current")]
    assert (
        world.svc.db.run("SELECT status FROM ai_case_results WHERE application_id=?", (aid,))[0][
            "status"
        ]
        == "stale_replaced"
    )
    assert world.svc.db.run(
        "SELECT superseded_at FROM document_extractions WHERE document_id=?", (pan["id"],)
    )[0]["superseded_at"]
    # only ONE new job was queued: for the new file; the GST job is untouched
    jobs = world.queue.for_application(aid)
    new_jobs = [j for j in jobs if j["id"] not in jobs_before.values()]
    assert [j["document_id"] for j in new_jobs] == [new_id] and len(jobs) == 3
    assert [j for j in jobs if j["id"] == jobs_before[gst["id"]]][0]["status"] == "succeeded"
    # notifications for owner and assigned officer
    kinds = lambda u: {
        r["kind"] for r in world.svc.db.run("SELECT kind FROM notifications WHERE user_id=?", (u,))
    }  # noqa: E731
    owner_id = world.svc.row(aid)["owner_user_id"]
    assert "replacement_received" in kinds(owner_id) and "document_replaced" in kinds(officer_id)

    make_worker(world).drain()
    assert reads == [new_id]  # exactly one document was read again; GST was not
    after = world.svc.db.run(
        "SELECT status,updated_at FROM ai_case_results WHERE application_id=?", (aid,)
    )[0]
    assert after["status"] != "stale_replaced" and after["updated_at"] != case_before["updated_at"]
    assert world.sup.run_row(aid)["status"] == "completed"
    docs = world.get(f"/api/applications/{aid}/agentic", headers=world.owner).json()
    assert {d["id"] for d in docs["documents"]} == {gst["id"], new_id}  # old version is not listed
    assert [v["version"] for v in docs["document_versions"] if v["logical_id"] == pan["id"]] == [
        1,
        2,
    ]
    assert docs["stage"]["label"] == "Officer Review"
    # replaced twice? the superseded one cannot be replaced again; same bytes are refused
    assert replace(world, aid, pan["id"], "pan3.pdf", new_pan).status_code == 409
    assert replace(world, aid, gst["id"], "dup.pdf", new_pan).status_code == 409
    assert replace(world, aid, gst["id"], "x.pdf", b"x", headers=world.owner2).status_code == 404


def test_replacement_request_is_auto_published_but_ambiguous_messages_are_drafts(world):
    aid = new_case(world)
    c = comm.CommunicationAgent(world.svc)
    from tests.ai.conftest import upload

    d = upload(world, aid, "a.pdf", synth.digital_pdf([synth.PAN_LINES]))
    pub = c.replacement_request(aid, d["id"], "unreadable")
    assert pub["disposition"] == "published" and pub["generation_mode"] == "deterministic"
    assert comm.CREATOR == "agent:communication"
    # same subject twice never duplicates
    assert c.replacement_request(aid, d["id"], "unreadable")["duplicate"] is True
    # a reason outside the owner-safe catalogue is NOT auto-sent
    d2 = upload(world, aid, "b.pdf", synth.digital_pdf([synth.GST_LINES]))
    dr = c.replacement_request(aid, d2["id"], "unclear")
    assert dr["disposition"] == "draft"
    adv = c.draft(aid, "adverse_notice", "x")
    assert adv["disposition"] == "draft"
    st = c.status_update(aid, "received")
    assert st["disposition"] == "published"
    owner_view = world.get(f"/api/applications/{aid}/chat", headers=world.owner).json()
    bodies = [m["body"] for m in owner_view]
    assert any("clearer or corrected copy" in b for b in bodies)
    assert not any("discuss your application" in b for b in bodies)  # drafts are hidden from owners
    officer_view = world.get(f"/api/applications/{aid}/chat", headers=world.manager).json()
    assert any(m["is_draft"] for m in officer_view)
    rows = world.svc.db.run("SELECT kind,disposition,created_by,gate_result FROM communication_log")
    assert {(r["kind"], r["disposition"]) for r in rows} == {
        ("replacement_request", "published"),
        ("replacement_request", "draft"),
        ("adverse_notice", "draft"),
        ("status_update", "published"),
    }
    assert {r["created_by"] for r in rows} == {"agent:communication"} and {
        r["gate_result"] for r in rows
    } == {"passed"}


def test_a_clear_file_of_unknown_type_is_never_called_hard_to_read(world):
    """Seen on the live site: a readable address proof, whose type the reader did not know, made the
    Supervisor ask the owner for a clearer copy, and Smart Checker report hard to read pages."""
    from tests.ai.conftest import upload

    aid = new_case(world)
    paper = b"SYNTHETIC TEST DOCUMENT\nBill (sample)\nAmount: 1,234.00\n"
    upload(world, aid, "note.txt", paper, "text/plain")
    make_worker(world).drain()
    for _ in range(4):
        world.sup.tick(aid)
        make_worker(world).drain()
    ext = world.svc.db.run("SELECT status, doc_type FROM document_extractions")
    assert [(e["status"], e["doc_type"]) for e in ext] == [("needs_review", "unknown")]
    done = {a["action"] for a in actions(world, aid)}
    assert "route_to_officer_review" in done
    assert not done & {"request_document_replacement", "request_alternative_extraction"}
    told = world.svc.db.run("SELECT body FROM notifications") + world.svc.db.run(
        "SELECT body FROM chat_messages WHERE application_id=?", (aid,)
    )
    assert told and not any("clearer" in t["body"] for t in told)
    checks = world.svc.db.run("SELECT checks_json, briefing_json FROM ai_case_results")[0]
    assert "hard to read" not in checks["checks_json"] + checks["briefing_json"]
    assert "what kind of document" in checks["checks_json"]


@pytest.mark.mocked_model
def test_model_phrasing_is_accepted_only_if_it_passes_every_gate(world):
    from tests.ai.conftest import upload

    aid = new_case(world)
    d = upload(world, aid, "a.pdf", synth.digital_pdf([synth.PAN_LINES]))
    good = "Could you please send a clearer copy of your document number 1? The file is too faint to read."
    agent = comm.CommunicationAgent(world.svc, FakeModel(lambda t, f: {"body": good}))
    # label must be kept: this phrasing drops "document number 1"? it keeps it, so accepted
    out = agent.replacement_request(aid, d["id"], "unreadable")
    assert out["generation_mode"] == "model" and out["disposition"] == "published"

    d2 = upload(world, aid, "b.pdf", synth.digital_pdf([synth.GST_LINES]))
    bad = comm.CommunicationAgent(
        world.svc, FakeModel(lambda t, f: {"body": "Your loan is approved, document number 2."})
    )
    out2 = bad.replacement_request(aid, d2["id"], "unreadable")
    assert out2["generation_mode"] == "deterministic"  # fell back to the approved template
    texts = [
        m["body"] for m in world.get(f"/api/applications/{aid}/chat", headers=world.owner).json()
    ]
    assert not any("approved" in t.lower() for t in texts)
    assert comm.gates("We will approve your application") is not None
    assert (
        comm.gates("Call 9876543210 now") == "pii" or comm.gates("Call 9876543210 now") is not None
    )


def test_unreadable_file_without_extraction_then_owner_replaces_it(world):
    aid = new_case(world)
    from tests.ai.conftest import upload

    bad = upload(world, aid, "bad.pdf", b"%PDF-1.4\n not really a pdf")
    upload(world, aid, "pan.pdf", synth.digital_pdf([synth.PAN_LINES]))
    make_worker(world).drain()
    # a corrupt file still has an (unusable) extraction, so the case proceeds to the officer while
    # the owner's replacement request is outstanding
    assert world.sup.run_row(aid)["status"] == "completed"
    ag = world.get(f"/api/applications/{aid}/agentic", headers=world.owner).json()
    by = {d["id"]: d for d in ag["documents"]}
    assert by[bad["id"]]["status_label"] == "Additional Documents Required"
    assert ag["stage"]["label"] == "Additional Documents Required"
    r = replace(world, aid, bad["id"], "gst.pdf", synth.digital_pdf([synth.GST_LINES]))
    assert r.status_code == 200
    make_worker(world).drain()
    assert world.sup.run_row(aid)["status"] == "completed"
    assert [a["action"] for a in actions(world, aid)][-1] == "complete"


def test_phase_function_for_unreadable_without_extraction_and_privacy_block():
    from finai.ai.supervisor import Supervisor

    doc = {"extraction": None, "job": "needs_human", "replacement_requested": True}
    base = {"decided": False, "docs": [doc], "jobs_in_flight": 0,
            "ai": {"privacy_blocked": False, "fresh": False, "has_briefing": False}}  # fmt: skip
    assert Supervisor._phase(base) == "waiting_for_owner"
    doc2 = {**doc, "replacement_requested": False}
    assert Supervisor._phase({**base, "docs": [doc2]}) == "needs_replacement"
    ok = {"extraction": "ok", "job": "succeeded", "replacement_requested": False}
    blocked = {**base, "docs": [ok], "ai": {**base["ai"], "privacy_blocked": True}}
    # a blocked case never reaches the AI step; it gets an officer first, then that person's review
    nobody = {**blocked, "assigned_officer_id": None, "assignment_state": None, "routed": False}
    assert Supervisor._phase(nobody) == "ready_for_assignment"
    assert Supervisor._phase({**nobody, "assigned_officer_id": "o1"}) == "needs_human"
