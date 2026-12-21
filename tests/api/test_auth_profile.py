import re
import time
from datetime import UTC, datetime, timedelta

import pyotp
import pytest
from apihelp import OFFICER_CODE, PW, make_settings, signup, with_users
from fastapi.testclient import TestClient

from finai import ratelimit
from finai.agent1.ocr_reader import OcrPage
from finai.api.app import create_app
from finai.auth import security as sec
from finai.db import Database
from finai.storage.local import LocalStorage


class FakeOcr:
    def read(self, path):
        return [OcrPage(["Firm: Acme"], 0.9)]


class Capture:
    dev_note = "Dev Mode: OTP logged on backend console"

    def __init__(self):
        self.sent = []

    def send(self, to, subject, body):
        self.sent.append((to, body))

    def code(self):
        return re.search(r"Code: (\d{6})", self.sent[-1][1]).group(1)


def mk(tmp_path, **kw):
    mail, db = Capture(), Database(":memory:")
    app = create_app(
        settings=make_settings(tmp_path, **kw),
        db=db,
        mailer=mail,
        workspace=tmp_path,
        ocr=FakeOcr(),
    )
    return TestClient(app), mail, db


REG = {
    "full_name": "Asha",
    "email": "asha@example.com",
    "password": PW,
    "account_type": "client",
    "organization": "Lakeshore",
}


def test_signup_login_and_me(tmp_path):
    c, _, _ = mk(tmp_path)
    h = signup(c, email="asha@example.com", name="Asha")
    me = c.get("/api/profile", headers=h).json()
    assert (
        me["email"] == "asha@example.com" and me["role"] == "owner" and me["packets_uploaded"] == 0
    )
    assert "password" not in str(me)
    ok = c.post("/api/auth/login", json={"email": "ASHA@example.com", "password": PW})
    assert ok.json()["step"] == "ok" and ok.json()["user"]["role"] == "owner"


def test_duplicate_email_and_wrong_password(tmp_path):
    c, _, _ = mk(tmp_path)
    signup(c, email="asha@example.com")
    assert c.post("/api/auth/register", json=REG).status_code == 409
    bad = c.post(
        "/api/auth/login", json={"email": "asha@example.com", "password": "nope-Nope-1234"}
    )
    ghost = c.post("/api/auth/login", json={"email": "no@example.com", "password": PW})
    assert bad.status_code == ghost.status_code == 401 and bad.json() == ghost.json()


@pytest.mark.parametrize("pw", ["short1A!", "alllowercase1234", "NoDigitsOrSymbolsHere"])
def test_weak_password_rejected(tmp_path, pw):
    c, _, _ = mk(tmp_path)
    assert c.post("/api/auth/register", json={**REG, "password": pw}).status_code == 422


def test_password_is_argon2_hashed(tmp_path):
    c, _, db = mk(tmp_path)
    signup(c, email="asha@example.com")
    h = db.run("SELECT password_hash FROM users")[0][0]
    assert h.startswith("$argon2id$") and PW not in h


def test_officer_invite_gate(tmp_path):
    c, _, _ = mk(tmp_path)
    off = {**REG, "account_type": "officer", "email": "o@example.com"}
    assert c.post("/api/auth/register", json=off).status_code == 403
    assert c.post("/api/auth/register", json={**off, "invite_code": "guess"}).status_code == 403
    assert (
        c.post("/api/auth/register", json={**off, "invite_code": OFFICER_CODE}).status_code == 200
    )
    from finai.config import Settings

    prod = Settings(uploads_dir=tmp_path / "u", jwt_secret="p" * 48)  # no invite, not demo
    app = create_app(settings=prod, workspace=tmp_path, ocr=FakeOcr())
    r = TestClient(app).post(
        "/api/auth/register", json={**off, "invite_code": "OFFICER-INVITE-DEV"}
    )
    assert r.status_code == 403
    assert TestClient(app).get("/api/auth/config").json()["officer_registration"] is True


def test_demo_mode_defaults_dev_invite(monkeypatch):
    from finai.config import Settings

    monkeypatch.setenv("FINAI_DEMO_MODE", "1")
    monkeypatch.delenv("FINAI_OFFICER_INVITE", raising=False)
    assert Settings.from_env().officer_invite == "OFFICER-INVITE-DEV"
    monkeypatch.setenv("FINAI_DEMO_MODE", "0")
    assert Settings.from_env().officer_invite is None


def test_email_otp_flow_and_never_in_response(tmp_path):
    c, mail, _ = mk(tmp_path, email_otp=True)
    r = c.post("/api/auth/register", json=REG)
    j = r.json()
    code = mail.code()
    assert j["step"] == "email_otp" and "token" not in j and code not in r.text
    assert j["dev_note"].startswith("Dev Mode")
    assert (
        c.post("/api/auth/verify", json={"challenge": j["challenge"], "code": "000000"}).status_code
        == 400
    )
    ok = c.post("/api/auth/verify", json={"challenge": j["challenge"], "code": code})
    assert ok.json()["step"] == "ok" and ok.json()["user"]["email_verified"] is True
    assert (
        c.post("/api/auth/verify", json={"challenge": j["challenge"], "code": code}).status_code
        == 400
    )  # single use
    lg = c.post("/api/auth/login", json={"email": REG["email"], "password": PW}).json()
    assert lg["step"] == "email_otp" and "token" not in lg


def test_otp_expiry_and_attempt_limit(tmp_path):
    c, mail, db = mk(tmp_path, email_otp=True)
    j = c.post("/api/auth/register", json=REG).json()
    code = mail.code()
    db.run(
        "UPDATE email_otp_codes SET expires_at=?",
        ((datetime.now(UTC) - timedelta(minutes=1)).isoformat(),),
    )
    r = c.post("/api/auth/verify", json={"challenge": j["challenge"], "code": code})
    assert r.status_code == 400 and "expired" in r.json()["detail"]
    assert c.post("/api/auth/resend-otp", json={"challenge": j["challenge"]}).json()["sent"] is True
    for _ in range(5):
        c.post("/api/auth/verify", json={"challenge": j["challenge"], "code": "000000"})
    assert (
        c.post(
            "/api/auth/verify", json={"challenge": j["challenge"], "code": mail.code()}
        ).status_code
        == 400
    )


def test_totp_enable_and_login_challenge(tmp_path):
    c, _, _ = mk(tmp_path)
    h = signup(c, email="asha@example.com")
    setup = c.post("/api/profile/2fa/setup", headers=h).json()
    assert (
        setup["qr"].startswith("data:image/svg+xml") and "otpauth://totp/" in setup["otpauth_uri"]
    )
    totp = pyotp.TOTP(setup["secret"])
    assert c.post("/api/profile/2fa/enable", headers=h, json={"code": "000000"}).status_code == 400
    assert (
        c.post("/api/profile/2fa/enable", headers=h, json={"code": totp.now()}).status_code == 200
    )
    lg = c.post("/api/auth/login", json={"email": "asha@example.com", "password": PW}).json()
    assert lg["step"] == "totp" and "token" not in lg
    assert (
        c.post(
            "/api/auth/verify", json={"challenge": lg["challenge"], "code": "000000"}
        ).status_code
        == 400
    )
    ok = c.post("/api/auth/verify", json={"challenge": lg["challenge"], "code": totp.now()}).json()
    h2 = {"Authorization": f"Bearer {ok['token']}"}
    assert c.get("/api/profile", headers=h2).json()["totp_enabled"] is True
    bad = c.post(
        "/api/profile/2fa/disable",
        headers=h2,
        json={"password": "wrong-Wrong-123", "code": totp.now()},
    )
    assert bad.status_code == 400
    off = c.post("/api/profile/2fa/disable", headers=h2, json={"password": PW, "code": totp.now()})
    assert off.status_code == 200
    assert (
        c.post("/api/auth/login", json={"email": "asha@example.com", "password": PW}).json()["step"]
        == "ok"
    )


def test_rbac_and_token_checks(tmp_path):
    c = with_users(mk(tmp_path)[0])
    assert c.get("/api/officer/packets", headers=c.C).status_code == 403
    assert c.get("/api/officer/packets").status_code == 401
    assert c.get("/api/client/packets", headers=c.O).status_code == 403
    assert (
        c.get("/api/officer/packets", headers={"Authorization": "Bearer junk"}).status_code == 401
    )
    expired = sec.make_token("t" * 48, "x", "access", -1, role="officer")
    assert (
        c.get("/api/officer/packets", headers={"Authorization": f"Bearer {expired}"}).status_code
        == 401
    )
    forged = sec.make_token(
        "other-secret-other-secret-other-secret!", "x", "access", 5, role="officer"
    )
    assert (
        c.get("/api/officer/packets", headers={"Authorization": f"Bearer {forged}"}).status_code
        == 401
    )
    mfa = sec.make_token("t" * 48, "x", "mfa", 5, need=[])
    assert c.get("/api/profile", headers={"Authorization": f"Bearer {mfa}"}).status_code == 401


def test_profile_update_and_password_change(tmp_path):
    c, _, _ = mk(tmp_path)
    h = signup(c, email="asha@example.com")
    r = c.patch(
        "/api/profile",
        headers=h,
        json={"full_name": "Asha K", "organization": "Pune Branch", "phone": ""},
    )
    assert r.json()["full_name"] == "Asha K" and r.json()["organization"] == "Pune Branch"
    assert (
        c.patch("/api/profile", headers=h, json={"full_name": " ", "organization": "x"}).status_code
        == 422
    )
    p = "/api/profile/password"
    assert (
        c.post(
            p,
            headers=h,
            json={"current_password": "wrong-Wrong-123", "new_password": "N3w-Passw0rd!!"},
        ).status_code
        == 400
    )
    assert (
        c.post(p, headers=h, json={"current_password": PW, "new_password": "weak"}).status_code
        == 422
    )
    assert (
        c.post(
            p, headers=h, json={"current_password": PW, "new_password": "N3w-Passw0rd!!"}
        ).status_code
        == 200
    )
    assert (
        c.post("/api/auth/login", json={"email": "asha@example.com", "password": PW}).status_code
        == 401
    )
    assert (
        c.post(
            "/api/auth/login", json={"email": "asha@example.com", "password": "N3w-Passw0rd!!"}
        ).status_code
        == 200
    )


def test_upload_persists_across_restart_and_is_owner_scoped(tmp_path):
    db_file = str(tmp_path / "f.db")
    cfg = make_settings(tmp_path, db_path=db_file)

    def boot():
        return TestClient(create_app(settings=cfg, workspace=tmp_path / "w", ocr=FakeOcr()))

    c = boot()
    ch = signup(c, email="asha@example.com", name="Asha")
    oh = signup(c, "officer", "o@example.com", "Meera")
    other = signup(c, email="b@example.com", name="Bee")
    body = (
        b'{"document": "PAN extract", "synthetic": true, "pan": "SYNTF0009R", "holder_name": "T"}'
    )
    files = [("files", ("scan (1).json", body)), ("files", ("note.txt", b"Synthetic note"))]
    r = c.post("/api/client/packets", files=files, data={"demo_ack": "true"}, headers=ch)
    assert r.status_code == 200, r.text
    pid = r.json()["packet_id"]
    assert sorted(r.json()["files"]) == ["note.txt", "scan_1_.json"]
    time.sleep(0.01)
    c2 = boot()  # a fresh process over the same SQLite file and uploads folder
    mine = c2.get("/api/client/packets", headers=ch).json()
    assert [p["packet_id"] for p in mine] == [pid]
    assert c2.get("/api/client/packets", headers=other).json() == []
    assert c2.get(f"/api/client/packets/{pid}", headers=other).status_code == 404
    assert [p["packet_id"] for p in c2.get("/api/officer/packets", headers=oh).json()] == [pid]
    assert c2.get("/api/officer/packets", headers=oh).json()[0]["owner"] == "Asha"
    assert c2.get(f"/api/officer/packets/{pid}", headers=oh).status_code == 200
    cite = c2.get(
        f"/api/officer/packets/{pid}/citation",
        headers=oh,
        params={"source_file": "scan_1_.json", "page": 1, "json_pointer": "/pan"},
    )
    assert cite.status_code == 200
    d = c2.get(f"/api/client/packets/{pid}/files/note.txt", headers=ch)
    assert d.content == b"Synthetic note" and d.headers["content-disposition"].startswith(
        "attachment"
    )
    assert c2.get(f"/api/client/packets/{pid}/files/note.txt", headers=other).status_code == 404
    assert (
        LocalStorage(cfg.uploads_dir).get(
            c2.get("/api/profile", headers=ch).json()["id"], pid, "note.txt"
        )
        == b"Synthetic note"
    )
    assert c2.get("/api/profile", headers=ch).json()["packets_uploaded"] == 1
    # officer decision persists too
    dr = c2.post(
        f"/api/officer/packets/{pid}/decision",
        headers=oh,
        json={"decision": "REQUEST_RESCAN", "reason": "Need more documents"},
    )
    assert dr.status_code == 200
    assert (
        boot().get(f"/api/officer/packets/{pid}", headers=oh).json()["decisions"][0]["decision"]
        == "REQUEST_RESCAN"
    )


def test_upload_errors_are_clear(tmp_path):
    c = with_users(mk(tmp_path)[0])
    up = lambda n, b: c.post(
        "/api/client/packets", files=[("files", (n, b))], data={"demo_ack": "true"}, headers=c.C
    )  # noqa: E731
    r = up("virus.exe", b"x")
    assert r.status_code == 400 and "virus.exe" in r.json()["detail"]
    assert up("big.txt", b"x" * (10 * 1024 * 1024 + 1)).status_code == 413
    assert up("a.json", b'{"pan": "ABCDE1234F"}').status_code == 422
    assert (
        c.post(
            "/api/client/packets",
            files=[("files", ("a.txt", b"x"))],
            data={"demo_ack": "false"},
            headers=c.C,
        ).status_code
        == 400
    )
    assert (
        c.post("/api/client/packets", files=[("files", ("a.txt", b"x"))], headers=c.C).status_code
        == 422
    )
    assert (
        c.post(
            "/api/client/packets", files=[("files", ("a.txt", b"x"))], data={"demo_ack": "true"}
        ).status_code
        == 401
    )
    assert (
        c.post(
            "/api/client/packets",
            files=[("files", ("a.txt", b"x"))],
            data={"demo_ack": "true"},
            headers=c.O,
        ).status_code
        == 403
    )


def test_login_locks_out_after_repeated_failures(tmp_path):
    c = TestClient(create_app(settings=make_settings(tmp_path), seed=False))
    signup(c, email="lock@example.com")
    bad = {"email": "lock@example.com", "password": "wrong-password"}
    assert [c.post("/api/auth/login", json=bad).status_code for _ in range(5)] == [401] * 5
    assert c.post("/api/auth/login", json=bad).status_code == 429
    good = {"email": "lock@example.com", "password": PW}
    assert (
        c.post("/api/auth/login", json=good).status_code == 429
    )  # locked even for the right password


def test_auth_endpoints_are_capped_per_ip(tmp_path, monkeypatch):
    monkeypatch.setitem(ratelimit.LIMITS, "signin", (30, 60))
    c = TestClient(create_app(settings=make_settings(tmp_path), seed=False))
    codes = [
        c.post("/api/auth/login", json={"email": f"u{i}@example.com", "password": "x"}).status_code
        for i in range(31)
    ]
    assert codes[:30] == [401] * 30 and codes[30] == 429


def test_session_probes_do_not_starve_sign_in(tmp_path):
    """A shared office address reloading pages must not use up the sign-in budget."""
    c = TestClient(create_app(settings=make_settings(tmp_path), seed=False))
    for _ in range(40):
        c.post(
            "/api/auth/refresh"
        )  # 401/403 without a cookie, but counted against the probe cap only
    bad = {"email": "a@example.com", "password": "x"}
    assert c.post("/api/auth/login", json=bad).status_code == 401


def test_vercel_client_ip_buckets_are_per_visitor(tmp_path, monkeypatch):
    monkeypatch.setitem(ratelimit.LIMITS, "signin", (30, 60))
    """Behind Vercel the real address comes from x-vercel-forwarded-for; elsewhere the header is ignored."""
    monkeypatch.setenv("VERCEL", "1")
    c = TestClient(create_app(settings=make_settings(tmp_path), seed=False))
    one = {"x-vercel-forwarded-for": "203.0.113.7"}
    codes = [
        c.post(
            "/api/auth/login", json={"email": f"u{i}@example.com", "password": "x"}, headers=one
        ).status_code
        for i in range(31)
    ]
    assert codes[-1] == 429
    other = {"x-vercel-forwarded-for": "203.0.113.8"}
    fresh = {"email": "b@example.com", "password": "x"}
    assert (
        c.post("/api/auth/login", json=fresh, headers=other).status_code == 401
    )  # a different visitor


def test_forwarding_header_is_ignored_off_vercel(tmp_path, monkeypatch):
    monkeypatch.setitem(ratelimit.LIMITS, "signin", (30, 60))
    monkeypatch.delenv("VERCEL", raising=False)
    c = TestClient(create_app(settings=make_settings(tmp_path), seed=False))
    codes = [
        c.post(
            "/api/auth/login",
            json={"email": f"u{i}@example.com", "password": "x"},
            headers={"x-vercel-forwarded-for": f"198.51.100.{i}"},
        ).status_code
        for i in range(31)
    ]
    assert codes[-1] == 429  # spoofing the header does not buy a fresh bucket
