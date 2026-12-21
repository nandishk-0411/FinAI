"""Rotating, revocable refresh sessions: HttpOnly cookie, CSRF, reuse detection, revocation."""

import pytest
from fastapi.testclient import TestClient
from tests.api.apihelp import PW, make_settings

from finai.api.app import create_app
from finai.auth import security as sec

CSRF = {"X-KYCBOT-CSRF": "1"}
NEW_PW = "An0ther-Str0ng-Pass!"


@pytest.fixture()
def c(tmp_path):
    cfg = make_settings(tmp_path, seed_demo=True, seed_demo_cases=False, seed_password=PW)
    cfg.db_path = str(tmp_path / "t.db")
    return TestClient(create_app(settings=cfg, workspace=tmp_path))


def sign_in(c, email="owner@kycbot.test", pw=PW):
    r = c.post("/api/auth/login", json={"email": email, "password": pw})
    assert r.status_code == 200, r.text
    return r


def bearer(r):
    return {"Authorization": f"Bearer {r.json()['token']}"}


def test_login_sets_httponly_strict_cookie_and_no_refresh_in_body(c):
    r = sign_in(c)
    cookie = r.headers["set-cookie"].lower()
    assert "kycbot_rt=" in cookie and "httponly" in cookie and "samesite=strict" in cookie
    assert "path=/api/auth" in cookie
    assert "_refresh" not in r.text and "refresh" not in r.json()
    assert r.headers["cache-control"] == "no-store"


def test_refresh_needs_csrf_header_and_same_origin(c):
    sign_in(c)
    assert c.post("/api/auth/refresh").status_code == 403
    bad = c.post("/api/auth/refresh", headers={**CSRF, "Origin": "https://evil.example"})
    assert bad.status_code == 403
    assert c.post("/api/auth/refresh", headers=CSRF).status_code == 200


def test_refresh_rotates_and_old_token_is_dead(c):
    sign_in(c)
    first = c.cookies.get("kycbot_rt")
    r = c.post("/api/auth/refresh", headers=CSRF)
    assert r.status_code == 200 and c.cookies.get("kycbot_rt") != first
    assert c.get("/api/auth/profile", headers=bearer(r)).status_code == 200
    # replaying the stolen first token after the grace window kills the whole family
    svc = c.app.state.auth
    row = svc.users.session_by_hash(sec.refresh_hash(svc.cfg.jwt_secret, first))
    svc.users.db.run(
        "UPDATE auth_sessions SET revoked_at='2000-01-01T00:00:00+00:00' WHERE id=?", (row["id"],)
    )
    c.cookies.clear()
    assert (
        c.post("/api/auth/refresh", headers={**CSRF, "Cookie": f"kycbot_rt={first}"}).status_code
        == 401
    )
    # the legitimate newest session in that family is revoked too
    assert c.get("/api/auth/profile", headers=bearer(r)).status_code == 401


def test_concurrent_refresh_inside_grace_is_retryable_not_fatal(c):
    sign_in(c)
    old = c.cookies.get("kycbot_rt")
    assert c.post("/api/auth/refresh", headers=CSRF).status_code == 200
    c.cookies.clear()
    r = c.post("/api/auth/refresh", headers={**CSRF, "Cookie": f"kycbot_rt={old}"})
    assert r.status_code == 409


def test_logout_revokes_access_and_refresh(c):
    r = sign_in(c)
    h = bearer(r)
    assert c.post("/api/auth/logout", headers={**CSRF, **h}).status_code == 200
    assert c.get("/api/auth/profile", headers=h).status_code == 401
    assert c.post("/api/auth/refresh", headers=CSRF).status_code == 401


def test_refresh_without_cookie_is_401(c):
    assert c.post("/api/auth/refresh", headers=CSRF).status_code == 401


def test_password_change_revokes_other_devices_keeps_this_one(c):
    a = sign_in(c)
    other = TestClient(c.app)
    b = sign_in(other)
    r = c.post(
        "/api/auth/change-password",
        headers=bearer(a),
        json={"current_password": PW, "new_password": NEW_PW},
    )
    assert r.status_code == 200
    assert c.get("/api/auth/profile", headers=bearer(a)).status_code == 200
    assert other.get("/api/auth/profile", headers=bearer(b)).status_code == 401
    assert other.post("/api/auth/refresh", headers=CSRF).status_code == 401


def test_suspension_revokes_sessions_and_blocks_refresh(c):
    m = sign_in(c, "manager@kycbot.test")
    o = TestClient(c.app)
    ro = sign_in(o, "officer@kycbot.test")
    staff = c.get("/api/manager/staff", headers=bearer(m)).json()
    oid = next(s["id"] for s in staff if s["email"] == "officer@kycbot.test")
    assert (
        c.patch(
            f"/api/manager/staff/{oid}", headers=bearer(m), json={"is_active": False}
        ).status_code
        == 200
    )
    assert o.get("/api/auth/profile", headers=bearer(ro)).status_code == 401
    assert o.post("/api/auth/refresh", headers=CSRF).status_code == 401


def test_only_hash_is_stored(c):
    sign_in(c)
    raw = c.cookies.get("kycbot_rt")
    rows = c.app.state.auth.users.db.run("SELECT token_hash FROM auth_sessions")
    assert rows and all(raw not in r["token_hash"] and r["token_hash"] != raw for r in rows)


def test_2fa_challenge_does_not_set_a_cookie(c):
    o = sign_in(c)
    h = bearer(o)
    setup = c.post("/api/profile/2fa/setup", headers=h).json()
    import pyotp

    code = pyotp.TOTP(setup["secret"]).now()
    assert c.post("/api/profile/2fa/enable", headers=h, json={"code": code}).status_code == 200
    fresh = TestClient(c.app)
    r = fresh.post("/api/auth/login", json={"email": "owner@kycbot.test", "password": PW})
    assert r.json()["step"] == "totp" and "set-cookie" not in r.headers
    assert fresh.post("/api/auth/refresh", headers=CSRF).status_code == 401
    ok = fresh.post(
        "/api/auth/verify",
        json={"challenge": r.json()["challenge"], "code": pyotp.TOTP(setup["secret"]).now()},
    )
    assert ok.status_code == 200 and "kycbot_rt=" in ok.headers["set-cookie"]


def test_wrong_credentials_never_issue_a_session(c):
    r = c.post("/api/auth/login", json={"email": "owner@kycbot.test", "password": "nope-nope-1A!"})
    assert r.status_code == 401 and "set-cookie" not in r.headers


def test_every_dead_or_bad_token_is_401_never_500(c):
    """Logged-out, rotated-away, tampered, wrong-type, expired and junk tokens all answer 401."""
    first = sign_in(c)
    old = first.json()["token"]
    rotated = c.post("/api/auth/refresh", headers=CSRF)  # old session is revoked by rotation
    assert rotated.status_code == 200
    live = rotated.json()["token"]
    assert (
        c.post("/api/auth/logout", headers={"Authorization": f"Bearer {live}", **CSRF}).status_code
        == 200
    )
    secret = c.app.state.cfg.jwt_secret if hasattr(c.app.state, "cfg") else None
    tokens = {
        "rotated": old,
        "logged_out": live,
        "junk": "x.y.z",
        "empty": "",
        "tampered": live[:-3] + "abc",
    }
    if secret:
        tokens["wrong_type"] = sec.make_token(secret, "someone", "refresh", 5)
        tokens["expired"] = sec.make_token(secret, "someone", "access", -5)
    for name, tok in tokens.items():
        for path in ("/api/applications", "/api/applications/APP-00000000", "/api/manager/staff"):
            r = c.get(path, headers={"Authorization": f"Bearer {tok}"})
            assert r.status_code == 401, (name, path, r.status_code, r.text)
