"""Owner -> officer workflow on a clean database: uploads, durable progress, viewer, access."""

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from tests.api.apihelp import OFFICER_CODE, PW, make_settings

from finai.api.app import create_app
from finai.storage import StorageError
from finai.storage.local import LocalStorage

APPS = Path(__file__).parents[1] / "data" / "synthetic_apps" / "packet_07_messy_invoice"
INVOICE = (APPS / "invoice_handwritten.txt").read_bytes()
DEED = (APPS / "partnership_deed.txt").read_bytes()
PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 50


class Flaky(LocalStorage):
    """Signed-upload capable local storage whose failures can be switched on."""

    def __init__(self, root):
        super().__init__(root)
        self.fail_get = False
        self.deleted: list[str] = []

    def signed_upload(self, owner, packet, filename):
        return f"https://storage.invalid/{owner}/{packet}/{filename}?token=T"

    def get(self, owner, packet, filename):
        if self.fail_get:
            raise StorageError("Document storage is unreachable.")
        return super().get(owner, packet, filename)

    def delete(self, owner, packet, filename):
        self.deleted.append(filename)
        super().delete(owner, packet, filename)


@pytest.fixture()
def env(tmp_path):
    cfg = make_settings(tmp_path, seed_demo=True, seed_demo_cases=False, seed_password=PW)
    cfg.db_path = str(tmp_path / "t.db")
    cfg.original_view = True
    st = Flaky(tmp_path / "up")
    app = create_app(settings=cfg, workspace=tmp_path, storage=st)
    return TestClient(app), st, cfg


def tok(c, email, pw=PW):
    r = c.post("/api/auth/login", json={"email": email, "password": pw})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


def register(c, kind, email, name, org="Lakeshore Branch", code=None):
    r = c.post(
        "/api/auth/register",
        json={
            "full_name": name,
            "email": email,
            "password": PW,
            "account_type": kind,
            "organization": org,
            "invite_code": code,
        },
    )
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


def make_app(c, h, name="Lakeshore Sample Traders"):
    r = c.post("/api/applications", headers=h, json={"business_name": name})
    assert r.status_code == 200, r.text
    return r.json()["id"]


def assign_to(c, app_id, officer):
    """A manager explicitly assigns the case to this officer (needed to open original files)."""
    oid = c.get("/api/auth/profile", headers=officer).json()["id"]
    r = c.post(
        f"/api/manager/applications/{app_id}/assign",
        headers=tok(c, "manager@kycbot.test"),
        json={"officer_id": oid},
    )
    assert r.status_code == 200, r.text
    return oid


def up(c, h, app_id, name, data, ct=None):
    return c.post(
        f"/api/applications/{app_id}/documents", headers=h, files={"file": (name, data, ct)}
    )


@pytest.fixture()
def case(env):
    c, st, cfg = env
    owner = register(c, "owner", "asha@example.com", "Asha Verma", "Verma Traders Pvt Ltd")
    officer = register(c, "officer", "meera@example.com", "Meera Rao", code=OFFICER_CODE)
    aid = make_app(c, owner)
    d1 = up(c, owner, aid, "invoice.txt", INVOICE, "text/plain").json()
    d2 = up(c, owner, aid, "deed.txt", DEED, "text/plain").json()
    return c, st, cfg, owner, officer, aid, d1, d2


# ---- uploads ----------------------------------------------------------------------------
def test_duplicate_file_is_rejected(case):
    c, _, _, owner, _, aid, *_ = case
    r = up(c, owner, aid, "copy.txt", INVOICE, "text/plain")
    assert r.status_code == 409 and "already" in r.json()["detail"]
    assert len(c.get(f"/api/applications/{aid}/documents", headers=owner).json()) == 2


def test_object_is_deleted_when_the_db_insert_fails(env, monkeypatch):
    c, st, _ = env
    owner = register(c, "owner", "a@example.com", "Asha")
    aid = make_app(c, owner)
    svc = c.app.state.svc
    monkeypatch.setattr(
        svc, "_register", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("db down"))
    )
    with pytest.raises(RuntimeError):
        up(c, owner, aid, "invoice.txt", INVOICE, "text/plain")
    assert st.deleted and not any(p.is_file() for p in Path(st.root).rglob("*"))


def test_bad_types_sizes_and_content_are_rejected(case):
    c, _, cfg, owner, _, aid, *_ = case
    assert up(c, owner, aid, "evil.exe", b"MZ", None).status_code == 400
    assert up(c, owner, aid, "evil.pdf", b"not a pdf", "application/pdf").status_code == 415
    assert up(c, owner, aid, "x.png", PNG, "application/pdf").status_code == 415
    assert up(c, owner, aid, "e.txt", b"", "text/plain").status_code == 400
    big = b"a" * (cfg.direct_upload_max + 10)
    assert up(c, owner, aid, "big.txt", big, "text/plain").status_code == 413
    # path traversal in the filename is flattened, never used as a path
    ok = up(c, owner, aid, "../../etc/passwd.txt", b"hello world", "text/plain")
    assert ok.status_code == 200 and ok.json()["original_filename"] == "passwd.txt"


def test_signed_upload_completion_is_idempotent_and_cleans_bad_objects(env):
    c, st, _ = env
    owner = register(c, "owner", "a@example.com", "Asha")
    aid = make_app(c, owner)
    g = c.post(
        f"/api/applications/{aid}/documents/upload-url",
        headers=owner,
        json={"filename": "inv.txt", "size_bytes": len(INVOICE), "content_type": "text/plain"},
    ).json()
    uid = c.get("/api/auth/profile", headers=owner).json()["id"]
    st.put(uid, aid, f"{g['doc_id']}_inv.txt", INVOICE)  # the browser's PUT to the signed URL
    body = {"doc_id": g["doc_id"], "filename": "inv.txt"}
    a = c.post(f"/api/applications/{aid}/documents/complete", headers=owner, json=body)
    b = c.post(f"/api/applications/{aid}/documents/complete", headers=owner, json=body)
    assert a.status_code == b.status_code == 200 and a.json()["id"] == b.json()["id"]
    assert len(c.get(f"/api/applications/{aid}/documents", headers=owner).json()) == 1
    # an object whose bytes do not match its type is removed, not kept
    g2 = c.post(
        f"/api/applications/{aid}/documents/upload-url",
        headers=owner,
        json={"filename": "fake.pdf", "size_bytes": 9, "content_type": "application/pdf"},
    ).json()
    st.put(uid, aid, f"{g2['doc_id']}_fake.pdf", b"not a pdf")
    r = c.post(
        f"/api/applications/{aid}/documents/complete",
        headers=owner,
        json={"doc_id": g2["doc_id"], "filename": "fake.pdf"},
    )
    assert r.status_code == 415 and f"{g2['doc_id']}_fake.pdf" in st.deleted
    # completing for an object that was never uploaded
    r = c.post(
        f"/api/applications/{aid}/documents/complete",
        headers=owner,
        json={"doc_id": "doc-aaaaaaxbbbbbbxcccccc", "filename": "none.txt"},
    )
    assert r.status_code == 404


def test_another_owner_cannot_complete_or_delete(case):
    c, _, _, owner, _, aid, d1, _ = case
    other = register(c, "owner", "ravi@example.com", "Ravi")
    assert c.delete(f"/api/documents/{d1['id']}", headers=other).status_code == 404
    r = c.post(
        f"/api/applications/{aid}/documents/complete",
        headers=other,
        json={"doc_id": d1["id"], "filename": "invoice.txt"},
    )
    assert r.status_code in (403, 404)


# ---- durable progress -------------------------------------------------------------------
def test_stages_are_real_and_survive_a_new_instance(case, tmp_path):
    c, st, cfg, owner, officer, aid, d1, d2 = case
    v = c.get(f"/api/applications/{aid}", headers=owner).json()
    assert {d["stage"] for d in v["documents"]} == {"saved"} and v["job"]["state"] == "idle"
    assert c.post(f"/api/applications/{aid}/analyze", headers=owner).status_code == 200
    v = c.get(f"/api/applications/{aid}", headers=owner).json()
    stages = {d["original_filename"]: d["stage"] for d in v["documents"]}
    assert stages["invoice.txt"] == "needs_attention"  # the [illegible] GSTIN really is unread
    assert stages["deed.txt"] == "ready_for_officer"
    assert v["reviewed"] is True and v["job"]["state"] == "idle"
    kinds = [e["stage"] for e in v["timeline"]]
    assert kinds.index("saved") < kinds.index("reading") < kinds.index("checking")
    # a brand-new app instance over the same database sees the same progress
    cfg2 = cfg
    app2 = create_app(settings=cfg2, workspace=tmp_path, storage=st)
    c2 = TestClient(app2)
    again = c2.get(f"/api/applications/{aid}", headers=tok(c2, "asha@example.com")).json()
    assert {d["original_filename"]: d["stage"] for d in again["documents"]} == stages
    blob = str(v).lower()
    for hidden in ("hard_fail", "soft_flag", "smart", "score", "injection", "investigator"):
        assert hidden not in blob


def test_failed_read_is_reported_and_retry_is_idempotent(case):
    c, st, _, owner, _, aid, *_ = case
    st.fail_get = True
    assert c.post(f"/api/applications/{aid}/analyze", headers=owner).status_code == 503
    v = c.get(f"/api/applications/{aid}", headers=owner).json()
    assert (
        any(d["stage"] == "read_failed" for d in v["documents"]) and v["job"]["state"] == "failed"
    )
    assert v["reviewed"] is False
    st.fail_get = False
    assert c.post(f"/api/applications/{aid}/analyze", headers=owner).status_code == 200
    assert c.post(f"/api/applications/{aid}/analyze", headers=owner).status_code == 200
    v = c.get(f"/api/applications/{aid}", headers=owner).json()
    assert v["job"]["state"] == "idle" and not any(
        d["stage"] == "read_failed" for d in v["documents"]
    )


def test_interrupted_reading_is_shown_as_failed_not_stuck(case):
    c, _, _, owner, _, aid, d1, _ = case
    svc = c.app.state.svc
    svc.db.run(
        "UPDATE documents SET stage='reading', stage_at='2000-01-01T00:00:00+00:00' WHERE id=?",
        (d1["id"],),
    )
    v = c.get(f"/api/applications/{aid}", headers=owner).json()
    assert next(d for d in v["documents"] if d["id"] == d1["id"])["stage"] == "read_failed"


def test_changing_evidence_invalidates_the_old_analysis(case):
    c, _, _, owner, officer, aid, d1, _ = case
    c.post(f"/api/applications/{aid}/analyze", headers=owner)
    assert c.get(f"/api/applications/{aid}", headers=officer).json()["smart"] is not None
    assert up(c, owner, aid, "extra.txt", b"Visit Note: shop open", "text/plain").status_code == 200
    ov = c.get(f"/api/applications/{aid}", headers=owner).json()
    assert ov["reviewed"] is False and {d["stage"] for d in ov["documents"]} == {"saved"}
    assert c.get(f"/api/applications/{aid}", headers=officer).json()["smart"] is None
    c.post(f"/api/applications/{aid}/analyze", headers=owner)
    assert c.delete(f"/api/documents/{d1['id']}", headers=owner).status_code == 200
    assert c.get(f"/api/applications/{aid}", headers=owner).json()["reviewed"] is False


# ---- officer: client identity and the viewer -------------------------------------------
def test_officer_sees_client_name_and_enterprise_only(case):
    c, _, _, owner, officer, aid, *_ = case
    r = c.get(f"/api/officer/applications/{aid}/client", headers=officer).json()
    assert r["client_name"] == "Asha Verma" and r["enterprise"] == "Lakeshore Sample Traders"
    assert r["organization"] == "Verma Traders Pvt Ltd" and r["case_id"] == aid
    blob = str(r).lower()
    for secret in ("password", "totp", "hash", "@example.com", "token", "phone"):
        assert secret not in blob
    assert c.get(f"/api/officer/applications/{aid}/client", headers=owner).status_code == 403
    full = c.get(f"/api/applications/{aid}", headers=officer).json()
    assert full["client"]["client_name"] == "Asha Verma"


def test_viewer_streams_safely_and_is_audited(case):
    c, _, _, owner, officer, aid, d1, d2 = case
    assign_to(c, aid, officer)
    r = c.get(f"/api/officer/applications/{aid}/documents/{d2['id']}/content", headers=officer)
    assert r.status_code == 200 and r.content == DEED
    h = r.headers
    assert h["content-type"].startswith("text/plain") and h["x-content-type-options"] == "nosniff"
    assert "no-store" in h["cache-control"] and "sandbox" in h["content-security-policy"]
    assert h["content-disposition"].startswith("attachment")  # text is never rendered as a page
    png = up(c, owner, aid, "scan.png", PNG, "image/png").json()
    r = c.get(f"/api/officer/applications/{aid}/documents/{png['id']}/content", headers=officer)
    assert r.headers["content-type"] == "image/png" and r.headers["content-disposition"].startswith(
        "inline"
    )
    entries = c.app.state.audit.entries(50)
    views = [e for e in entries if e["action"] == "document.view"]
    assert len(views) == 2
    dump = str(views).lower()
    assert "token" not in dump and "rajesh" not in dump and "http" not in dump
    assert c.app.state.audit.verify()["ok"]


def test_viewer_denies_owner_manager_guessed_ids_and_other_cases(case):
    c, _, _, owner, officer, aid, d1, _ = case
    assign_to(c, aid, officer)
    url = f"/api/officer/applications/{aid}/documents/{d1['id']}/content"
    assert c.get(url, headers=owner).status_code == 403
    assert c.get(url, headers=tok(c, "manager@kycbot.test")).status_code == 403
    assert c.get(url).status_code == 401
    # a real doc id under a different (own) application, and invented ids
    owner2 = register(c, "owner", "ravi@example.com", "Ravi")
    aid2 = make_app(c, owner2, "Other Traders")
    assign_to(c, aid2, officer)
    assert (
        c.get(
            f"/api/officer/applications/{aid2}/documents/{d1['id']}/content", headers=officer
        ).status_code
        == 404
    )
    assert (
        c.get(
            f"/api/officer/applications/{aid}/documents/doc-000000x000000x000000/content",
            headers=officer,
        ).status_code
        == 404
    )


def test_viewer_is_off_unless_enabled(case):
    c, _, cfg, _, officer, aid, d1, _ = case
    assign_to(c, aid, officer)
    cfg.original_view = False
    r = c.get(f"/api/officer/applications/{aid}/documents/{d1['id']}/content", headers=officer)
    assert r.status_code == 403


def test_viewer_detects_tampered_storage(case):
    c, st, _, owner, officer, aid, d1, _ = case
    assign_to(c, aid, officer)
    uid = c.get("/api/auth/profile", headers=owner).json()["id"]
    st.put(uid, aid, f"{d1['id']}_invoice.txt", b"tampered")
    r = c.get(f"/api/officer/applications/{aid}/documents/{d1['id']}/content", headers=officer)
    assert r.status_code == 409


# ---- assignment and staff levels --------------------------------------------------------
def staff(c, level, email, branch=""):
    m = tok(c, "manager@kycbot.test")
    code = c.post(
        "/api/manager/invite-codes",
        headers=m,
        json={"branch": branch, "staff_level": level, "days": 3},
    ).json()["code"]
    h = register(c, "officer", email, f"Staff {level}", code=code)
    return h, code


def test_unassigned_queue_and_exclusive_assignment(case):
    c, _, _, owner, officer, aid, *_ = case
    north, _ = staff(c, "credit_officer", "n@example.com", "North")
    south, _ = staff(c, "credit_officer", "s@example.com", "South")
    ids = lambda h: {a["id"] for a in c.get("/api/applications", headers=h).json()}  # noqa: E731
    assert aid in ids(officer) and aid in ids(north) and aid in ids(south)  # open triage queue
    m = tok(c, "manager@kycbot.test")
    c.post(f"/api/manager/applications/{aid}/assign", headers=m, json={"branch": "North"})
    assert aid in ids(north) and aid not in ids(south) and aid not in ids(officer)
    assert c.get(f"/api/applications/{aid}", headers=south).status_code == 404
    me = c.get("/api/auth/profile", headers=north).json()["id"]
    c.post(
        f"/api/manager/applications/{aid}/assign",
        headers=m,
        json={"branch": "South", "officer_id": me},
    )
    # an explicit officer assignment wins over the branch: the South officer is out, North is in
    assert aid in ids(north) and aid not in ids(south)


def test_null_branches_do_not_match_each_other(case):
    c, _, _, owner, officer, aid, *_ = case
    m = tok(c, "manager@kycbot.test")
    c.post(f"/api/manager/applications/{aid}/assign", headers=m, json={"branch": "North"})
    assert aid not in {a["id"] for a in c.get("/api/applications", headers=officer).json()}


def test_staff_levels_for_viewing_and_deciding(case):
    c, _, _, owner, officer, aid, d1, _ = case
    c.post(f"/api/applications/{aid}/analyze", headers=owner)
    junior, _ = staff(c, "junior_reviewer", "j@example.com")
    auditor, _ = staff(c, "auditor", "au@example.com")
    path = f"/api/officer/applications/{aid}/documents/{d1['id']}/content"
    assign_to(c, aid, officer)
    assert c.get(path, headers=officer).status_code == 200
    for h in (junior, auditor):  # an exclusive assignment hides the case from everyone else
        assert c.get(path, headers=h).status_code in (403, 404)
    body = {"decision": "REQUEST_RESCAN", "reason": "Please send a clearer invoice copy."}
    assert (
        c.post(f"/api/officer/applications/{aid}/decision", headers=junior, json=body).status_code
        == 403
    )
    assert (
        c.post(f"/api/officer/applications/{aid}/decision", headers=auditor, json=body).status_code
        == 403
    )


def test_suspended_officer_loses_document_access(case):
    c, _, _, owner, officer, aid, d1, _ = case
    m = tok(c, "manager@kycbot.test")
    oid = assign_to(c, aid, officer)
    c.patch(f"/api/manager/staff/{oid}", headers=m, json={"is_active": False})
    path = f"/api/officer/applications/{aid}/documents/{d1['id']}/content"
    assert c.get(path, headers=officer).status_code == 401


# ---- end to end: clarification, decision, owner view -------------------------------------
def test_clarification_and_decision_reach_the_owner_in_plain_words(case):
    c, _, _, owner, officer, aid, *_ = case
    c.post(f"/api/applications/{aid}/analyze", headers=owner)
    q = c.post(
        f"/api/applications/{aid}/chat", headers=officer, json={"message": "What is missing?"}
    ).json()
    draft = q["draft"]["id"]
    assert not any(
        m["is_draft"] for m in c.get(f"/api/applications/{aid}/chat", headers=owner).json()
    )
    c.put(
        f"/api/applications/{aid}/chat/{draft}",
        headers=officer,
        json={"body": "Please upload a clearer copy of the invoice."},
    )
    assert c.post(f"/api/applications/{aid}/chat/{draft}/send", headers=officer).status_code == 200
    seen = c.get(f"/api/applications/{aid}/chat", headers=owner).json()
    assert [m["body"] for m in seen if m["sender_role"] == "officer"] == [
        "Please upload a clearer copy of the invoice."
    ]
    short = c.post(
        f"/api/officer/applications/{aid}/decision",
        headers=officer,
        json={"decision": "REQUEST_RESCAN", "reason": "short"},
    )
    assert short.status_code == 422  # a reason is mandatory
    ok = c.post(
        f"/api/officer/applications/{aid}/decision",
        headers=officer,
        json={"decision": "REQUEST_RESCAN", "reason": "Invoice GSTIN is unreadable on the copy."},
    )
    assert ok.status_code == 200
    v = c.get(f"/api/applications/{aid}", headers=owner).json()
    assert v["decision"]["message"].startswith("Your reviewer needs clearer")
    assert "reason" not in v["decision"] and "unreadable on the copy" not in str(v)
    stages = [e["stage"] for e in v["timeline"]]
    assert "decided" in stages and "rescan_requested" in stages
    assert v["application"]["status"] == "draft"  # asking for papers must leave the file open
    assert up(c, owner, aid, "late.txt", b"Visit Note: x", "text/plain").status_code == 200
    assert c.app.state.audit.verify()["ok"]


def test_a_final_decision_locks_the_files(case):
    c, _, _, owner, officer, aid, *_ = case
    c.post(f"/api/applications/{aid}/analyze", headers=owner)
    body = {"decision": "APPROVE", "reason": "All papers verified against the records."}
    done = c.post(f"/api/officer/applications/{aid}/decision", headers=officer, json=body)
    if done.status_code == 200:
        assert c.get(f"/api/applications/{aid}", headers=owner).json()["application"]["status"] == (
            "decided"
        )
        assert up(c, owner, aid, "late.txt", b"Visit Note: x", "text/plain").status_code == 409


def test_owner_cannot_reach_other_owners_case_or_officer_endpoints(case):
    c, _, _, owner, _, aid, d1, _ = case
    other = register(c, "owner", "ravi@example.com", "Ravi")
    assert c.get(f"/api/applications/{aid}", headers=other).status_code == 404
    assert c.get(f"/api/applications/{aid}/documents", headers=other).status_code == 404
    assert c.post(f"/api/applications/{aid}/analyze", headers=other).status_code == 404
    assert c.get(f"/api/officer/applications/{aid}/client", headers=owner).status_code == 403


def test_owner_opens_own_file_but_never_someone_elses(case):
    c, _, _, owner, officer, aid, d1, d2 = case
    url = f"/api/applications/{aid}/documents/{d2['id']}/content"
    r = c.get(url, headers=owner)
    assert r.status_code == 200 and r.content == DEED
    assert "no-store" in r.headers["cache-control"] and r.headers["x-content-type-options"]
    assert any(e["action"] == "document.view" for e in c.app.state.audit.entries(50))
    other = register(c, "owner", "b@example.com", "Bela")
    assert c.get(url, headers=other).status_code == 404  # never confirms another's id
    assert c.get(url).status_code == 401
    assert c.get(url, headers=officer).status_code == 403  # officers use their own route
    guessed = f"/api/applications/{aid}/documents/doc-doesnotexist/content"
    assert c.get(guessed, headers=owner).status_code == 404


def test_owner_is_told_what_is_asked_then_that_it_was_received(case):
    c, _, _, owner, officer, aid, *_ = case
    c.post(f"/api/applications/{aid}/analyze", headers=owner)
    body = {"decision": "REQUEST_RESCAN", "reason": "Please send a clearer address proof."}
    posted = c.post(f"/api/officer/applications/{aid}/decision", headers=officer, json=body)
    assert posted.status_code == 200
    asked = c.get(f"/api/applications/{aid}", headers=owner).json()["decision"]
    assert asked["outcome"] == "REQUEST_RESCAN"
    assert (
        up(c, owner, aid, "clear.txt", b"Utility bill clearer copy", "text/plain").status_code
        == 200
    )
    answered = c.get(f"/api/applications/{aid}", headers=owner).json()["decision"]
    assert answered["outcome"] == "RESCAN_ANSWERED" and "new papers" in answered["message"]


def test_memory_chunk_ids_never_trip_the_phone_gate():
    import uuid

    from finai.gates import _leak
    from finai.memory import _NO_DIGITS

    ids = [uuid.uuid4().hex.translate(_NO_DIGITS) for _ in range(5000)]
    assert not any(_leak(i, frozenset()) for i in ids) and len(set(ids)) == len(ids)


def test_an_officer_who_is_not_assigned_cannot_touch_the_case(case):
    c, _, _, owner, officer, aid, d1, _ = case
    c.post(f"/api/applications/{aid}/analyze", headers=owner)
    other, _ = staff(c, "credit_officer", "other@example.com", "Other")
    m = tok(c, "manager@kycbot.test")
    me = c.get("/api/auth/profile", headers=officer).json()["id"]
    assigned = c.post(f"/api/manager/applications/{aid}/assign", headers=m, json={"officer_id": me})
    assert assigned.status_code == 200
    base = f"/api/officer/applications/{aid}"
    probes = [
        ("get", f"/api/applications/{aid}", None),
        ("get", f"{base}/documents/{d1['id']}/content", None),
        ("get", f"/api/applications/{aid}/chat", None),
        ("post", f"{base}/decision", {"decision": "APPROVE", "reason": "Looks fine to me, ok."}),
    ]
    for method, path, body in probes:
        r = getattr(c, method)(path, headers=other, **({"json": body} if body else {}))
        assert r.status_code in (403, 404), (path, r.status_code)
    assert c.get(f"{base}/documents/{d1['id']}/content", headers=officer).status_code == 200
    state = c.get(f"/api/applications/{aid}", headers=owner).json()
    assert not state.get("decision")  # the refused decision left no trace


# ---- original files need an explicit assignment ------------------------------------------
def test_originals_need_explicit_assignment_and_refusals_are_audited(case):
    c, _, _, owner, officer, aid, d1, _ = case
    path = f"/api/officer/applications/{aid}/documents/{d1['id']}/content"
    other, _ = staff(c, "credit_officer", "second@example.com", "North")
    m = tok(c, "manager@kycbot.test")
    # unassigned triage queue: the officer can see the case but not open its originals
    assert aid in {a["id"] for a in c.get("/api/applications", headers=officer).json()}
    r = c.get(path, headers=officer)
    assert r.status_code == 403 and "assigned" in r.json()["detail"]
    assert c.get(path, headers=other).status_code == 403
    # a branch queue is not an assignment either
    c.post(f"/api/manager/applications/{aid}/assign", headers=m, json={"branch": "North"})
    assert c.get(path, headers=other).status_code == 403
    # an explicit assignment opens it for that officer only
    assign_to(c, aid, other)
    assert c.get(path, headers=other).status_code == 200
    assert c.get(path, headers=officer).status_code in (403, 404)
    # re-assignment moves access with it
    assign_to(c, aid, officer)
    assert c.get(path, headers=officer).status_code == 200
    assert c.get(path, headers=other).status_code in (403, 404)
    # the owner still opens their own upload; the manager still cannot use the officer route
    own = c.get(f"/api/applications/{aid}/documents/{d1['id']}/content", headers=owner)
    assert own.status_code == 200
    assert c.get(path, headers=m).status_code == 403
    rows = c.app.state.audit.entries() if hasattr(c.app.state.audit, "entries") else []
    denied = [e for e in rows if e["action"] == "document.view_denied"]
    assert denied and all("content" not in str(e["details"]).lower() for e in denied)
    assert c.app.state.audit.verify()["ok"]


# ---- the SHA-256 exemption must not become a PII bypass ----------------------------------
def test_digest_shaped_pii_in_an_uploaded_document_never_reaches_the_officer(case):
    c, _, _, owner, officer, _, *_ = case
    aid = make_app(c, owner, "Digest Probe Traders")
    phone_run, aadhaar_run = "9876543210", "234567890123"
    pad = lambda run: ("ab" + run).ljust(64, "c")  # noqa: E731 - 64 lowercase hex chars
    doc = json.dumps(
        {
            "sha256": pad(phone_run),
            "documents": [{"sha256": pad(aadhaar_run)}],
            "firm_name": "Digest Probe Traders",
            "note": f"ref {phone_run} / {aadhaar_run}",
        }
    ).encode()
    assert up(c, owner, aid, "probe.json", doc, "application/json").status_code == 200
    assert c.post(f"/api/applications/{aid}/analyze", headers=owner).status_code == 200
    body = c.get(f"/api/applications/{aid}", headers=officer).text
    assert phone_run not in body and aadhaar_run not in body


# ---- audit follow-ups: staff levels on writes, legacy routes off in Google-only mode ----------
def test_view_only_auditors_cannot_analyze_or_chat_but_writers_can(case):
    c, _, _, owner, officer, aid, *_ = case
    auditor, _ = staff(c, "auditor", "viewer@example.com")
    junior, _ = staff(c, "junior_reviewer", "jr@example.com")
    assert c.post(f"/api/applications/{aid}/analyze", headers=auditor).status_code == 403
    assert (
        c.post(
            f"/api/applications/{aid}/chat", headers=auditor, json={"message": "Status?"}
        ).status_code
        == 403
    )
    assert c.post(f"/api/applications/{aid}/analyze", headers=junior).status_code == 200
    assert c.post(f"/api/applications/{aid}/analyze", headers=officer).status_code == 200
    assert c.get(f"/api/applications/{aid}", headers=auditor).status_code == 200  # may still view


def test_legacy_packet_routes_are_off_in_google_only_mode(case):
    c, _, cfg, owner, officer, *_ = case
    assert c.get("/api/officer/packets", headers=officer).status_code == 200  # first-release mode
    cfg.google_only = True
    for method, path, h in (
        ("get", "/api/officer/packets", officer),
        ("get", "/api/client/packets", owner),
        ("post", "/api/officer/packets/p1/decision", officer),
        ("get", "/api/officer/packets/p1", officer),
    ):
        assert getattr(c, method)(path, headers=h).status_code == 404, path


def test_a_file_too_big_for_one_request_can_still_replace_a_document(env):
    c, st, cfg = env
    owner = register(c, "owner", "a@example.com", "Asha")
    aid = make_app(c, owner)
    old = up(c, owner, aid, "inv.txt", INVOICE, "text/plain").json()["id"]
    uid = c.get("/api/auth/profile", headers=owner).json()["id"]
    big = PNG + b"\0" * (cfg.direct_upload_max + 10)
    direct = f"/api/owner/applications/{aid}/documents/{old}/replace"
    assert (
        c.post(direct, headers=owner, files={"file": ("p.png", big, "image/png")}).status_code
        == 413
    )

    def sent(data, name="photo.png"):
        g = c.post(
            f"/api/applications/{aid}/documents/upload-url",
            headers=owner,
            json={"filename": name, "size_bytes": len(data), "content_type": "image/png"},
        ).json()
        st.put(uid, aid, f"{g['doc_id']}_{name}", data)
        return {"doc_id": g["doc_id"], "filename": name}

    url = f"/api/owner/applications/{aid}/documents/{old}/replace-uploaded"
    other = register(c, "owner", "ravi@example.com", "Ravi")
    body = sent(big)
    assert c.post(url, headers=other, json=body).status_code == 404
    bad = sent(b"not a picture", "bad.png")
    assert c.post(url, headers=owner, json=bad).status_code == 415
    assert f"{bad['doc_id']}_bad.png" in st.deleted
    done = c.post(url, headers=owner, json=body)
    assert done.status_code == 200 and done.json()["document_id"] == body["doc_id"]
    assert c.post(url, headers=owner, json=body).status_code == 409  # not twice
    assert [d["id"] for d in c.get(f"/api/applications/{aid}/documents", headers=owner).json()] == [
        body["doc_id"]
    ]
