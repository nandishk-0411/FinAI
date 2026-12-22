"""Backend gaps reported by the frontend: stale smart check after replacement, officer-requested
replacement, workspace decision reason, reading status, assignment policy."""

from tests.agentic.conftest import make_worker, synth, uid, uploaded_case
from tests.ai.agentic import decision_body
from tests.ai.conftest import upload

INV_BAD = ["Tax Invoice", "Quantity: 10", "Rate: 100", "Total: 1500"]
INV_GOOD = ["Tax Invoice", "Quantity: 10", "Rate: 100", "Total: 1000"]


def pdf(lines):
    return synth.digital_pdf([lines])


def officer_of(c, aid):
    """Headers of the officer the case was auto-assigned to."""
    return (
        c.officer
        if c.svc.row(aid)["assigned_officer_id"] == uid(c, "off@example.com")
        else c.officer2
    )


def decide(c, aid, decision="APPROVE"):
    return c.post(
        f"/api/officer/applications/{aid}/decision",
        headers=officer_of(c, aid),
        json=decision_body(c, aid, officer_of(c, aid), decision, "Reviewed against the documents."),
    )


def replace(c, aid, doc_id, name, data):
    return c.post(
        f"/api/applications/{aid}/documents/{doc_id}/replace",
        headers=c.owner,
        files={"file": (name, data, "application/pdf")},
    )


def case_with_invoice(c, lines):
    aid, _, _ = uploaded_case(c)
    inv = upload(c, aid, "invoice.pdf", pdf(lines))
    make_worker(c).drain()
    r = c.post(f"/api/applications/{aid}/analyze", headers=officer_of(c, aid))
    assert r.status_code == 200, r.text
    return aid, inv


def test_replacement_refreshes_the_decision_gate_without_manual_analyze(world):
    aid, inv = case_with_invoice(world, INV_BAD)
    assert world.sup.run_row(aid)  # supervisor ran
    assert world.svc.run_row(aid)["smart"]["overall"] == "HARD_FAIL"
    assert decide(world, aid).status_code == 409
    r = replace(world, aid, inv["id"], "invoice2.pdf", pdf(INV_GOOD))
    assert r.status_code == 200, r.text
    make_worker(world).drain()
    assert world.svc.run_row(aid)["smart"]["overall"] != "HARD_FAIL"
    assert decide(world, aid).status_code == 200


def test_still_failing_replacement_keeps_blocking(world):
    aid, inv = case_with_invoice(world, INV_BAD)
    bad2 = ["Tax Invoice", "Quantity: 10", "Rate: 100", "Total: 1600"]
    assert replace(world, aid, inv["id"], "invoice2.pdf", pdf(bad2)).status_code == 200
    make_worker(world).drain()
    assert world.svc.run_row(aid)["smart"]["overall"] == "HARD_FAIL"
    assert decide(world, aid).status_code == 409


def workspace(c, aid):
    r = c.get(f"/api/officer/cases/{aid}/workspace", headers=officer_of(c, aid))
    assert r.status_code == 200, r.text
    return r.json()


def test_workspace_decision_carries_the_recorded_reason_for_officers_only(world):
    aid, _, _ = uploaded_case(world)
    make_worker(world).drain()
    assert workspace(world, aid)["decision"] is None
    reason = "Reviewed against the documents; internal note ZEBRA-77."
    r = world.post(
        f"/api/officer/applications/{aid}/decision",
        headers=officer_of(world, aid),
        json=decision_body(world, aid, officer_of(world, aid), "APPROVE", reason),
    )
    assert r.status_code == 200, r.text
    d = workspace(world, aid)["decision"]
    assert set(d) == {"outcome", "at", "by", "reason"}
    assert d["outcome"] == "APPROVE" and d["reason"] == reason
    for path in ("overview", "summary", "report"):
        t = world.get(f"/api/owner/applications/{aid}/{path}", headers=world.owner).text
        assert "ZEBRA-77" not in t, path


def test_unread_document_has_explicit_reading_state_and_keeps_status_null(world):
    aid, _, _ = uploaded_case(world)  # queued, worker has not run
    world.svc.db.run(
        "UPDATE applications SET assigned_officer_id=? WHERE id=?",
        (uid(world, "off@example.com"), aid),
    )
    docs = workspace(world, aid)["documents"]
    assert docs and all(d["reading"]["status"] is None for d in docs)
    assert all(d["reading"]["state"] == "not_read" for d in docs)
    make_worker(world).drain()
    docs = workspace(world, aid)["documents"]
    assert all(d["reading"]["state"] == d["reading"]["status"] for d in docs)
    assert all(d["reading"]["state"] != "not_read" for d in docs)


def test_job_ids_never_look_like_phone_numbers_to_the_output_gate(world, monkeypatch):
    import types
    import uuid as real_uuid

    from finai import ids as ids_mod
    from finai.gates import output_gate

    n = iter(range(100))
    fake = types.SimpleNamespace(
        uuid4=lambda: real_uuid.UUID(hex=f"a9876543210a98{next(n):02d}" + "3210987654321098")
    )
    monkeypatch.setattr(ids_mod, "uuid", fake)
    aid, _, _ = uploaded_case(world)
    ids = [j["id"] for j in world.queue.for_application(aid)]
    assert len(ids) == 2
    assert [j["id"] for j in output_gate({"jobs": [{"id": i} for i in ids]})["jobs"]] == ids


# ---- officer requests a replacement of one document -----------------------------------------
def req(
    c, aid, doc_id, reason="The scan is cut off at the bottom; please upload the full page.", h=None
):
    return c.post(
        f"/api/officer/cases/{aid}/documents/{doc_id}/request-replacement",
        headers=h or officer_of(c, aid),
        json={"reason": reason},
    )


def read_case(c):
    aid, gst, pan = uploaded_case(c)
    make_worker(c).drain()
    return aid, gst, pan


def test_request_replacement_is_assigned_officer_only(world):
    aid, gst, pan = read_case(world)
    other = world.officer2 if officer_of(world, aid) is world.officer else world.officer
    assert req(world, aid, pan["id"], h=other).status_code == 404
    assert req(world, aid, pan["id"], h=world.owner).status_code == 403
    assert req(world, aid, pan["id"], h=world.manager).status_code == 403
    assert req(world, aid, "doc-nope").status_code == 404


def test_request_replacement_validates_the_reason(world):
    aid, gst, pan = read_case(world)
    for bad in (None, "", "   ", "short", "x" * 301, "Please resend ABCDE1234F now thanks"):
        body = {} if bad is None else {"reason": bad}
        r = world.post(
            f"/api/officer/cases/{aid}/documents/{pan['id']}/request-replacement",
            headers=officer_of(world, aid),
            json=body,
        )
        assert r.status_code == 422, (bad, r.status_code, r.text)


def test_request_replacement_reaches_the_owner_and_blocks_the_stage(world):
    aid, gst, pan = read_case(world)
    reason = "The scan is cut off at the bottom; please upload the full page."
    r = req(world, aid, pan["id"], reason)
    assert r.status_code == 200, r.text
    assert r.json()["duplicate"] is False and r.json()["document_id"] == pan["id"]
    chat = world.get(f"/api/owner/applications/{aid}/chat", headers=world.owner).json()
    msgs = [m for m in chat if "PAN card" in m["body"] and reason.rstrip(".") in m["body"]]
    assert len(msgs) == 1 and not msgs[0]["is_draft"] and "pan.pdf" in msgs[0]["body"]
    owner_id = world.svc.row(aid)["owner_user_id"]
    assert (
        world.svc.db.run(
            "SELECT COUNT(*) AS n FROM notifications WHERE user_id=? AND kind='officer_replacement_request'",
            (owner_id,),
        )[0]["n"]
        == 1
    )
    ov = world.get(f"/api/owner/applications/{aid}/overview", headers=world.owner).json()
    assert ov["stage"] == "Additional Documents Required"
    d = {x["document_id"]: x for x in ov["documents_detail"]}
    assert d[pan["id"]]["needs_replacement"] and not d[gst["id"]]["needs_replacement"]
    assert any(o["document_id"] == pan["id"] for o in ov["outstanding"])
    ws = workspace(world, aid)
    assert ws["stage"]["stage"] == "Additional Documents Required"
    assert [x["document_id"] for x in ws["document_replacement_requests"]] == [pan["id"]]
    assert ws["document_replacement_requests"][0]["reason"] == reason
    ev = world.svc.db.run("SELECT * FROM audit_log WHERE action='document.replacement_requested'")
    assert len(ev) == 1 and ev[0]["target_id"] == pan["id"]


def test_request_replacement_is_idempotent_per_document_and_reason(world):
    aid, gst, pan = read_case(world)
    assert req(world, aid, pan["id"]).json()["duplicate"] is False
    again = req(
        world, aid, pan["id"], "  The scan is cut off at the bottom; please upload the full page. "
    )
    assert again.status_code == 200 and again.json()["duplicate"] is True
    n = lambda: len(  # noqa: E731
        [
            m
            for m in world.get(f"/api/owner/applications/{aid}/chat", headers=world.owner).json()
            if "PAN card" in m["body"]
        ]
    )
    assert n() == 1
    assert (
        req(world, aid, pan["id"], "The photo is too dark to read the name.").json()["duplicate"]
        is False
    )
    assert n() == 2
    assert (
        len(
            world.svc.db.run(
                "SELECT 1 FROM audit_log WHERE action='document.replacement_requested'"
            )
        )
        == 2
    )


def test_request_is_resolved_when_the_owner_replaces_the_document(world):
    aid, gst, pan = read_case(world)
    assert req(world, aid, pan["id"]).status_code == 200
    assert (
        replace(
            world, aid, pan["id"], "pan2.pdf", pdf(synth.PAN_LINES + ["Father: Copy"])
        ).status_code
        == 200
    )
    ws = workspace(world, aid)
    assert ws["document_replacement_requests"][0]["status"] == "replaced"
    assert ws["stage"]["stage"] != "Additional Documents Required"
    # the replaced (superseded) version can no longer be the target of a new request
    assert req(world, aid, pan["id"], "Another reason for the old file.").status_code == 409


# ---- auto-assignment policy: least loaded, ties to the oldest last assignment ----------------
def test_auto_assignment_follows_least_loaded_then_oldest_last_assigned(world):
    from tests.ai.conftest import new_case
    from tests.api.apihelp import signup

    signup(world, "officer", "off3@example.com", "Chitra Officer")
    a, b, c = (uid(world, e) for e in ("off@example.com", "off2@example.com", "off3@example.com"))
    for o, last in (
        (a, "2022-01-01T00:00:00+00:00"),
        (b, "2020-01-01T00:00:00+00:00"),
        (c, "2021-01-01T00:00:00+00:00"),
    ):
        world.asg.upsert_profile(o, "available")
        world.svc.db.run(
            "UPDATE officer_profiles SET last_assigned_at=? WHERE user_id=?", (last, o)
        )
    for o, n in ((a, 3), (b, 1), (c, 1)):  # existing open cases: A 3, B 1, C 1
        for i in range(n):
            world.svc.db.run(
                "UPDATE applications SET assigned_officer_id=? WHERE id=?",
                (o, new_case(world, name=f"Pre{o[:4]}{i}")),
            )
    picked = []
    for i in range(5):
        aid = new_case(world, name=f"Auto{i}")
        res = world.asg.assign(aid)
        assert res["state"] == "assigned"
        picked.append(res["officer_id"])
    # B and C tie at 1 (B assigned longest ago), then C is lighter, B/C tie again, C is lighter,
    # then all three tie at 3 and A was assigned longest ago.
    assert picked == [b, c, b, c, a]

    world.asg.upsert_profile(c, "away")  # an unavailable officer is never picked, whatever the load
    world.svc.db.run("UPDATE users SET is_active=0 WHERE id=?", (a,))  # nor an inactive one
    assert world.asg.assign(new_case(world, name="OnlyB"))["officer_id"] == b
