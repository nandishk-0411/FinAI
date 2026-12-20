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
