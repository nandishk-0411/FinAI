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
