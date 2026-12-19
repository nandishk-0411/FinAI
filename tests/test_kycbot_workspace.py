from datetime import date

import pyotp
import pytest
from fastapi.testclient import TestClient
from tests.api.apihelp import PW, make_settings, signup

from finai.agent1.reader import read_files
from finai.agent1.shield import ShieldError, mask
from finai.api.app import create_app
from finai.config import Settings
from finai.smart_checker import run_smart_checks

PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 50


@pytest.fixture()
def c(tmp_path):
    cfg = make_settings(tmp_path, seed_demo=True, seed_password=PW)
    cfg.db_path = str(tmp_path / "t.db")
    app = create_app(settings=cfg, workspace=tmp_path)
    cl = TestClient(app)
    cl.app_ = app
    return cl


def login(c, email):
    r = c.post("/api/auth/login", json={"email": email, "password": PW})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


def test_seed_demo_accounts_and_seven_apps(c):
    m, o, w = (login(c, f"{n}@kycbot.test") for n in ("manager", "officer", "owner"))
    apps = c.get("/api/applications", headers=w).json()
    assert len(apps) == 7
    assert c.get("/api/applications", headers=m).status_code == 200
    ov = {a["id"]: a for a in apps}
    p7 = c.get("/api/applications/APP-SEED07", headers=o).json()
    assert p7["smart"]["overall"] == "HARD_FAIL"
    assert "invoice_math" in {
        k["kind"] for k in p7["smart"]["checks"] if k["status"] == "HARD_FAIL"
    }
    p1 = c.get("/api/applications/APP-SEED01", headers=o).json()
    assert p1["smart"]["overall"] in ("PASS", "SOFT_FLAG")
    assert ov["APP-SEED07"]["documents"] == 3


def test_packet07_agents(c):
    o = login(c, "officer@kycbot.test")
    p7 = c.get("/api/applications/APP-SEED07", headers=o).json()
    inv = p7["investigator"]
    assert inv["can_approve"] is False and inv["issues"]
    for i in inv["issues"]:
        assert len(i["everyday"]) == 2 and i["worrying"]["citations"] and i["settlement_document"]
    kinds = {i["kind"] for i in inv["issues"]}
    assert {"invoice_math", "clause", "unreadable"} <= kinds
    assert any(f["kind"] == "choice" and f["picked"] == "SUSPECTED_INJECTION" for f in inv["flags"])
    cp = p7["case_partner"]
    assert cp["shifting_explanations"] == ["invoice difference"]
    assert 3 <= len(cp["officer_questions"]) <= 5 and cp["owner_checklist"]
    blob = str(p7)
    assert "Rajesh" not in blob and "Meena" not in blob


def test_owner_view_hides_internals(c):
    w = login(c, "owner@kycbot.test")
    v = c.get("/api/applications/APP-SEED07", headers=w).json()
    assert set(v) == {
        "application",
        "documents",
        "checklist",
        "reviewed",
        "job",
        "timeline",
        "decision",
    }
    r = c.post(
        "/api/applications/APP-SEED07/chat", headers=w, json={"message": "Will I get approved?"}
    ).json()
    t = r["reply"]["body"].lower()
    assert "can't promise" in t and "fraud" not in t
    r = c.post(
        "/api/applications/APP-SEED07/chat", headers=w, json={"message": "what do I need to bring?"}
    ).json()
    assert (
        "hard_fail" not in r["reply"]["body"].lower() and "score" not in r["reply"]["body"].lower()
    )
    esc = c.post(
        "/api/applications/APP-SEED07/chat",
        headers=w,
        json={"message": "please call me", "escalate": True},
    ).json()
    assert esc["escalated"] is True


def test_officer_draft_only_visible_after_send(c):
    o, w = login(c, "officer@kycbot.test"), login(c, "owner@kycbot.test")
    r = c.post(
        "/api/applications/APP-SEED07/chat",
        headers=o,
        json={"message": "why was it flagged? summary"},
    ).json()
    assert r["reply"]["citations"] and r["draft"]["is_draft"]
    assert all(
        not m["is_draft"] for m in c.get("/api/applications/APP-SEED07/chat", headers=w).json()
    )
    sent = c.post(f"/api/applications/APP-SEED07/chat/{r['draft']['id']}/send", headers=o)
    assert sent.status_code == 200 and sent.json()["is_draft"] is False
    assert any(
        m["sender_role"] == "officer"
        for m in c.get("/api/applications/APP-SEED07/chat", headers=w).json()
    )


def test_override_keeps_original_and_reruns(c):
    o = login(c, "officer@kycbot.test")
    p7 = c.get("/api/applications/APP-SEED07", headers=o).json()
    unread = next(
        f | {"source_file": d["source_file"]}
        for d in p7["reader"]["documents"]
        for f in d["fields"]
        if f["value"] == "[cannot read]"
    )
    body = {
        "source_file": unread["source_file"],
        "line": unread["line"],
        "field": "gstin",
        "officer_value": "29SYNTF0001R1ZI",
        "reason": "Confirmed against the original at the branch.",
    }
    r = c.post("/api/officer/applications/APP-SEED07/override", headers=o, json=body)
    assert r.status_code == 200, r.text
    after = r.json()
    assert after["overrides"][0]["field"] == "gstin"
    assert not any(i["kind"] == "unreadable" for i in after["investigator"]["issues"])
    assert any(k["kind"] == "gstin" and k["status"] == "PASS" for k in after["smart"]["checks"])
    assert (
        c.post("/api/officer/applications/APP-SEED07/override", headers=o, json=body).status_code
        == 409
    )
    run = c.app_.state.svc.run_row("APP-SEED07")
    assert "[cannot read]" in str(run["reader"])  # paper value kept
    assert c.app_.state.audit.verify()["ok"]


def test_mcp_live_traces_and_gate1(c):
    o = login(c, "officer@kycbot.test")
    ok = c.post(
        "/api/officer/mcp/invoke",
        headers=o,
        json={"tool": "get_smart_check_results", "args": {"application_id": "APP-SEED07"}},
    ).json()
    assert ok["blocked"] is False and ok["result"]["overall"] == "HARD_FAIL"
    bad = c.post(
        "/api/officer/mcp/invoke",
        headers=o,
        json={
            "tool": "request_officer_decision",
            "args": {
                "packet_id": "APP-SEED07",
                "decision": "APPROVE",
                "reason": "Looks fine to me.",
            },
        },
    ).json()
    assert bad["blocked"] is True and "HARD_FAIL" in bad["reason"]
    short = c.post(
        "/api/officer/mcp/invoke",
        headers=o,
        json={
            "tool": "request_officer_decision",
            "args": {"packet_id": "APP-SEED07", "decision": "REQUEST_RESCAN", "reason": "no"},
        },
    ).json()
    assert short["blocked"] and "10 to 1000" in short["reason"]
    badid = c.post(
        "/api/officer/mcp/invoke",
        headers=o,
        json={"tool": "get_smart_check_results", "args": {"application_id": "../x"}},
    ).json()
    assert badid["blocked"]
    tr = c.get("/api/officer/mcp/traces", headers=o).json()
    assert {"OK", "BLOCKED_GATE1"} <= {t["status"] for t in tr}
    assert any(t["caller"].startswith("analyze") for t in tr)  # agents went through MCP too
    assert any(t["gate_1_result"].startswith("BLOCKED") for t in tr)


def test_decision_endpoint_refuses_approve_on_hard_fail(c):
    o = login(c, "officer@kycbot.test")
    r = c.post(
        "/api/officer/applications/APP-SEED07/decision",
        headers=o,
        json={"decision": "APPROVE", "reason": "I think this is okay really."},
    )
    assert r.status_code == 409
    ok = c.post(
        "/api/officer/applications/APP-SEED07/decision",
        headers=o,
        json={"decision": "REQUEST_RESCAN", "reason": "Rescan the smudged GSTIN line."},
    )
    assert ok.status_code == 200


def test_rag_isolation(c):
    mem = c.app_.state.svc.memory
    mem.add("biz-a", None, "Visit 1", "visit_note", "Topic: roof | Explanation: leaking")
    mem.add("biz-b", None, "Visit 1", "visit_note", "Topic: roof | Explanation: fine")
    got = mem.search("biz-a", "roof explanation", 10)
    assert len(got) == 1 and "leaking" in got[0]["text"]
    assert all("Rajesh" not in x["text"] for x in mem.all_for("packet_07_messy_invoice"))


def test_shield_masks_and_fails_closed():
    t = "Owner Name: Rajesh Kumar PAN ABCDE1234F GSTIN 29ABCDE1234F1Z5 ph 9876543210 a@b.com 1234 5678 9012"
    out = mask(t).text
    for bad in ("Rajesh", "ABCDE1234F", "9876543210", "a@b.com", "1234 5678"):
        assert bad not in out
    with pytest.raises(ShieldError):
        from finai.agent1.shield import assert_clean

        assert_clean(t)


def test_smart_checker_pure():
    r = read_files({"i.txt": b"Qty: 3\nRate: 10\nTotal: 31\nGSTIN: 29SYNTF0001R1ZA"})
    s = run_smart_checks(r, date(2026, 12, 15))
    st = {(c.kind, c.status) for c in s.checks}
    assert ("invoice_math", "HARD_FAIL") in st and ("gstin", "HARD_FAIL") in st


def test_auth_invite_codes_rbac_and_suspend(c):
    m, w = login(c, "manager@kycbot.test"), login(c, "owner@kycbot.test")
    assert c.post("/api/manager/invite-codes", headers=w, json={}).status_code == 403
    code = c.post(
        "/api/manager/invite-codes", headers=m, json={"branch": "North", "staff_level": "auditor"}
    ).json()["code"]
    reg = {
        "full_name": "Aud Itor",
        "email": "aud@example.com",
        "password": PW,
        "account_type": "officer",
        "organization": "North",
        "invite_code": code,
    }
    assert c.post("/api/auth/register", json=reg).status_code == 200
    assert (
        c.post("/api/auth/register", json={**reg, "email": "x@example.com"}).status_code == 403
    )  # single use
    code2 = c.post("/api/manager/invite-codes", headers=m, json={}).json()["code"]
    assert c.delete(f"/api/manager/invite-codes/{code2}", headers=m).status_code == 200
    assert (
        c.post(
            "/api/auth/register", json={**reg, "email": "y@example.com", "invite_code": code2}
        ).status_code
        == 403
    )
    staff = c.get("/api/manager/staff", headers=m).json()
    aud = next(s for s in staff if s["email"] == "aud@example.com")
    assert aud["staff_level"] == "auditor" and aud["branch"] == "North"
    ah = login_as(c, "aud@example.com")
    assert c.get("/api/manager/audit", headers=ah).json()["chain"]["ok"]
    assert (
        c.post(
            "/api/officer/applications/APP-SEED07/decision",
            headers=ah,
            json={"decision": "REQUEST_RESCAN", "reason": "auditors cannot decide"},
        ).status_code
        == 403
    )
    c.patch(f"/api/manager/staff/{aud['id']}", headers=m, json={"is_active": False})
    assert (
        c.post("/api/auth/login", json={"email": "aud@example.com", "password": PW}).status_code
        == 403
    )
    assert c.get("/api/applications", headers=ah).status_code == 401


def login_as(c, email):
    return login(c, email)


def test_email_otp_and_totp_toggle(tmp_path, capfd):
    cfg = make_settings(tmp_path, email_otp=True)
    c = TestClient(create_app(settings=cfg, workspace=tmp_path))
    body = {"full_name": "Ann", "email": "ann@example.com", "password": PW, "organization": "X"}
    r = c.post("/api/auth/register", json=body).json()
    assert r["step"] == "email_otp"
    import re

    code = re.search(r"Code: (\d{6})", capfd.readouterr().err).group(1)
    ok = c.post("/api/auth/verify-otp", json={"challenge": r["challenge"], "code": code}).json()
    assert ok["step"] == "ok" and ok["user"]["role"] == "owner"
    h = {"Authorization": f"Bearer {ok['token']}"}
    sec = c.post("/api/auth/2fa/setup", headers=h).json()["secret"]
    assert c.post(
        "/api/auth/2fa/toggle", headers=h, json={"enable": True, "code": pyotp.TOTP(sec).now()}
    ).json()["totp_enabled"]
    assert (
        c.put(
            "/api/auth/profile", headers=h, json={"full_name": "Ann B", "organization": "X"}
        ).json()["full_name"]
        == "Ann B"
    )
    assert (
        c.post(
            "/api/auth/change-password",
            headers=h,
            json={"current_password": PW, "new_password": PW + "x9"},
        ).status_code
        == 200
    )


def test_upload_validation_persistence_and_delete(c, tmp_path):
    w = login(c, "owner@kycbot.test")
    a = c.post("/api/applications", headers=w, json={"business_name": "Test Traders"}).json()["id"]
    up = lambda n, b, ct="": c.post(
        f"/api/applications/{a}/documents", headers=w, files={"file": (n, b, ct)}
    )  # noqa: E731
    assert up("x.exe", b"MZ").status_code == 400
    assert up("a.png", b"not a png", "image/png").status_code == 415
    assert up("a.png", PNG, "application/pdf").status_code == 415
    assert up("a.pdf", b"%PDF-" + b"0" * (4 * 1024 * 1024)).status_code == 413
    ok = up("../../my doc.png", PNG, "image/png")
    assert ok.status_code == 200 and ok.json()["original_filename"] == "my_doc.png"
    # survives a restart: a fresh app on the same DB and vault still lists it
    cfg = c.app_.state.svc.cfg
    c2 = TestClient(create_app(settings=cfg, workspace=tmp_path))
    assert len(c2.get(f"/api/applications/{a}/documents", headers=w).json()) == 1
    other = signup(c, "owner", "other@example.com", "Other")
    assert c.delete(f"/api/documents/{ok.json()['id']}", headers=other).status_code == 404
    assert c.delete(f"/api/documents/{ok.json()['id']}", headers=w).status_code == 200
    assert c.get(f"/api/applications/{a}/documents", headers=w).json() == []


def test_audit_chain_detects_tampering(c):
    audit = c.app_.state.audit
    assert audit.verify()["ok"]
    svc = c.app_.state.svc
    svc.db.run("UPDATE audit_log SET action='tampered' WHERE id=2")
    assert (
        audit.verify() == {"ok": False, "entries": 2, "first_bad_id": 2} or not audit.verify()["ok"]
    )


def test_manager_toggles(c):
    m, w = login(c, "manager@kycbot.test"), login(c, "owner@kycbot.test")
    assert (
        c.put("/api/manager/system", headers=m, json={"chat_enabled": False}).json()["chat_enabled"]
        is False
    )
    assert (
        c.post("/api/applications/APP-SEED07/chat", headers=w, json={"message": "hi"}).status_code
        == 503
    )
    assert "usage" in c.get("/api/manager/system", headers=m).json()
    assert Settings().use_supabase is False


def test_supabase_storage_private_signed_upload():
    import httpx

    from finai.storage.supabase import SupabaseStorage

    seen = []

    def h(req):
        seen.append((req.method, req.url.path))
        return httpx.Response(
            200, json={"url": "/object/upload/sign/pannadesk-documents/o/a/k?token=t"}
        )

    s = SupabaseStorage(
        "https://x.supabase.co",
        "svc",
        "pannadesk-documents",
        httpx.Client(transport=httpx.MockTransport(h)),
    )
    assert s.signed_upload("o", "a", "k.txt").endswith("token=t")
    s.delete("o", "a", "k.txt")
    assert seen[-1][0] == "DELETE" and "/object/pannadesk-documents/" in seen[-1][1]


def test_decider_http_falls_back_to_sample(c):
    from finai.agents.decision import JevClient
    from finai.agents.investigator import investigate

    class Boom(JevClient):
        def _request(self, task, facts):
            import httpx

            raise httpx.ConnectError("x")

    run = c.app_.state.svc.run_row("APP-SEED07")
    from finai.agents.facts import build_facts

    out = investigate(build_facts(run["reader"], run["smart"]), Boom("http://x"))
    assert "fallback" in out["decider"] and out["issues"]


def test_snippet_forecast_safety_and_ai_mode(c):
    o, m = login(c, "officer@kycbot.test"), login(c, "manager@kycbot.test")
    sn = c.get(
        "/api/officer/applications/APP-SEED07/snippet",
        headers=o,
        params={"source_file": "partnership_deed.txt", "line": 2},
    ).json()
    assert any(x["cited"] for x in sn["lines"]) and "Rajesh" not in str(sn)
    assert c.get("/api/officer/applications/APP-SEED04/forecast", headers=o).status_code == 200
    assert c.get("/api/officer/applications/APP-SEED07/forecast", headers=o).status_code == 404
    sf = c.get("/api/officer/applications/APP-SEED07/safety", headers=o).json()
    assert sf["chain"]["ok"] and sf["history"]
    lst = c.get("/api/applications", headers=o).json()
    assert {a["id"]: a["verdict"] for a in lst}["APP-SEED03"] == "HARD_FAIL"
    w = login(c, "owner@kycbot.test")
    assert "verdict" not in c.get("/api/applications", headers=w).json()[0]
    assert c.put("/api/manager/system", headers=m, json={"ai_mode": "live"}).status_code == 409
    assert (
        c.put("/api/manager/system", headers=m, json={"ai_mode": "sample"}).json()["ai_mode"]
        == "sample"
    )


def test_mcp_case_tools_and_traces_obey_branch_assignment(c):
    manager = login(c, "manager@kycbot.test")
    officer = login(c, "officer@kycbot.test")
    app_id = "APP-SEED07"
    assert c.get(f"/api/applications/{app_id}", headers=officer).status_code == 200
    assert c.get("/api/officer/mcp/traces", headers=officer).status_code == 200
    moved = c.post(
        f"/api/manager/applications/{app_id}/assign",
        headers=manager,
        json={"branch": "Independent QA branch"},
    )
    assert moved.status_code == 200
    assert c.get(f"/api/applications/{app_id}", headers=officer).status_code == 404
    for tool in (
        "get_application_context",
        "get_investigator_report",
        "get_smart_check_results",
        "search_case_memory",
    ):
        args = {"application_id": app_id}
        if tool == "search_case_memory":
            args["query"] = "invoice"
        response = c.post(
            "/api/officer/mcp/invoke", headers=officer, json={"tool": tool, "args": args}
        )
        assert response.status_code == 404, response.text
    denied = c.post(
        "/api/officer/mcp/invoke",
        headers=officer,
        json={
            "tool": "request_officer_decision",
            "args": {
                "packet_id": app_id,
                "decision": "REQUEST_RESCAN",
                "reason": "Please upload a clearer image.",
            },
        },
    )
    assert denied.status_code == 404
    denied_traces = c.get(
        "/api/officer/mcp/traces", headers=officer, params={"application_id": app_id}
    )
    assert denied_traces.status_code == 404
    visible = c.get("/api/officer/mcp/traces", headers=officer)
    assert visible.status_code == 200
    assert all(t["application_id"] != app_id for t in visible.json())


def test_portal_reader_uses_configured_ocr_and_flags_unreadable_pages():
    from finai.agent1.ocr_reader import OcrPage

    class TestOCR:
        def read(self, path):
            assert path.read_bytes() == PNG
            return [OcrPage(["Qty: 2", "Rate: 30", "Total: 60"], confidence=0.95)]

    r = read_files({"invoice.png": PNG}, ocr=TestOCR())
    assert r.documents[0].fields[2].value == "60"
    assert any(
        k.kind == "invoice_math" and k.status == "PASS"
        for k in run_smart_checks(r, date(2026, 12, 15)).checks
    )

    class BlurryOCR:
        def read(self, path):
            return [OcrPage(["Total: 60"], confidence=0.4)]

    r = read_files({"blurry.png": PNG}, ocr=BlurryOCR())
    assert r.documents[0].skipped_reason and not r.documents[0].fields
    assert any(
        k.kind == "unreadable" and k.status == "SOFT_FLAG"
        for k in run_smart_checks(r, date(2026, 12, 15)).checks
    )


def test_opaque_ids_do_not_trigger_pii_filter(monkeypatch):
    from uuid import UUID

    from finai import applications
    from finai.gates import output_gate

    monkeypatch.setattr(
        applications.uuid, "uuid4", lambda: UUID("12345678-9012-3456-7890-123456789012")
    )
    for prefix in ("msg", "doc"):
        ident = applications._opaque_id(prefix)
        assert output_gate({"id": ident})["id"] == ident
