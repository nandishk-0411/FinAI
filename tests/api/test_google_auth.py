"""Google OAuth authorization boundary regression tests."""

from types import SimpleNamespace

import pytest

from finai.auth.google import provision, validated_google
from finai.auth.security import AuthError


def google_user():
    return {
        "id": "verified-supabase-user",
        "email": "owner@example.com",
        "email_confirmed_at": "2026-01-01",
        "app_metadata": {"provider": "google"},
        "identities": [
            {
                "provider": "google",
                "identity_data": {"email": "owner@example.com", "email_verified": True},
            }
        ],
    }


def test_google_identity_must_be_verified():
    user = google_user()
    assert validated_google(user)[:2] == ("verified-supabase-user", "owner@example.com")
    user["identities"][0]["identity_data"]["email_verified"] = False
    with pytest.raises(AuthError):
        validated_google(user)


def test_google_provider_required():
    user = google_user()
    user["app_metadata"]["provider"] = "email"
    with pytest.raises(AuthError):
        validated_google(user)


def test_client_cannot_make_itself_manager():
    from finai.auth.repo import SqliteUserRepository
    from finai.db import Database

    db = Database()
    cfg = SimpleNamespace(google_manager_emails="authorized@example.com")
    auth = SimpleNamespace(users=SqliteUserRepository(db))
    with pytest.raises(AuthError):
        provision(
            cfg,
            db,
            auth,
            validated_google(google_user()),
            {
                "role": "manager",
                "organization": "",
                "invite_code": "",
            },
        )
    assert not db.run("SELECT id FROM users")


def _provision_env():
    from finai.auth.repo import SqliteUserRepository
    from finai.db import Database

    db = Database()
    cfg = SimpleNamespace(google_manager_emails="boss@example.com")
    users = SqliteUserRepository(db)
    return db, cfg, SimpleNamespace(users=users), users


def _intent(role, code=""):
    return {"role": role, "organization": "Acme Traders", "invite_code": code}


def _invite(users, code, expires_at):
    users.create_invite(code, "Main", "officer", "mgr", expires_at)


def test_officer_needs_valid_invite_and_it_is_single_use():
    db, cfg, auth, users = _provision_env()
    _invite(users, "GOOD", "2999-01-01T00:00:00+00:00")
    with pytest.raises(AuthError):
        provision(cfg, db, auth, validated_google(google_user()), _intent("officer", "NOPE"))
    officer = provision(cfg, db, auth, validated_google(google_user()), _intent("officer", "GOOD"))
    assert officer.role == "officer"
    other = google_user()
    other["id"], other["email"] = "second", "second@example.com"
    other["identities"][0]["identity_data"]["email"] = "second@example.com"
    with pytest.raises(AuthError):
        provision(cfg, db, auth, validated_google(other), _intent("officer", "GOOD"))


def test_expired_and_revoked_invites_are_rejected():
    db, cfg, auth, users = _provision_env()
    _invite(users, "OLD", "2000-01-01T00:00:00+00:00")
    _invite(users, "GONE", "2999-01-01T00:00:00+00:00")
    assert users.revoke_invite("GONE")
    for code in ("OLD", "GONE"):
        with pytest.raises(AuthError):
            provision(cfg, db, auth, validated_google(google_user()), _intent("officer", code))
    assert not db.run("SELECT id FROM users")


def test_authorized_manager_only_and_owner_cannot_use_manager_email():
    db, cfg, auth, users = _provision_env()
    boss = google_user()
    boss["id"], boss["email"] = "boss-sub", "boss@example.com"
    boss["identities"][0]["identity_data"]["email"] = "boss@example.com"
    with pytest.raises(AuthError):  # a manager email cannot register through another portal
        provision(cfg, db, auth, validated_google(boss), _intent("owner"))
    assert provision(cfg, db, auth, validated_google(boss), _intent("manager")).role == "manager"


def test_production_requires_persistence(monkeypatch):
    from finai.config import Settings

    monkeypatch.setenv("VERCEL_ENV", "production")
    monkeypatch.setenv("FINAI_JWT_SECRET", "x" * 40)
    assert Settings.from_env().require_persistence is True


def test_origin_allowlist_is_exact_and_https_only():
    from finai.auth.google import allowed_origins, origin_of

    assert origin_of("https://App.Example.com") == "https://app.example.com"
    for bad in (
        "http://app.example.com",
        "https://app.example.com/path",
        "https://app.example.com?x=1",
        "https://user@app.example.com",
        "javascript:alert(1)",
        "",
        None,
    ):
        assert origin_of(bad) is None
    cfg = SimpleNamespace(
        google_site_url="https://live.example.com",
        google_allowed_origins="https://stage.example.com, http://evil.example.com, junk",
    )
    assert allowed_origins(cfg) == {"https://live.example.com", "https://stage.example.com"}
    assert "https://evil.example.com" not in allowed_origins(cfg)


def test_password_flows_are_disabled_in_google_only_mode():
    from finai.auth.repo import SqliteUserRepository
    from finai.auth.service import AuthService
    from finai.config import Settings
    from finai.db import Database

    cfg = Settings(google_only=True)
    svc = AuthService(cfg, SqliteUserRepository(Database()), mailer=SimpleNamespace())
    with pytest.raises(AuthError) as e:
        svc.login("a@example.com", "Passw0rd!long")
    assert e.value.status == 403
    with pytest.raises(AuthError):
        svc.register(
            full_name="A",
            email="a@example.com",
            password="Passw0rd!long",
            account_type="owner",
            organization="X",
            phone=None,
            invite=None,
        )
    with pytest.raises(AuthError):
        svc.verify("x", "000000")


def test_index_html_is_never_cached_by_etag(tmp_path):
    from fastapi.testclient import TestClient
    from tests.api.apihelp import make_settings

    from finai.api.app import create_app

    web = tmp_path / "dist"
    (web / "assets").mkdir(parents=True)
    (web / "index.html").write_text("<html>new build</html>")
    app = create_app(settings=make_settings(tmp_path), workspace=tmp_path, frontend_dir=web)
    r = TestClient(app).get("/")
    assert r.status_code == 200 and "new build" in r.text
    assert r.headers["cache-control"] == "no-store"
    assert "etag" not in r.headers and "last-modified" not in r.headers
