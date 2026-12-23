"""Empty-demo and required-persistence safeguards."""

import pytest
from fastapi.testclient import TestClient
from tests.api.apihelp import PW, make_settings

from finai.api.app import create_app


def test_demo_accounts_without_fixture_cases(tmp_path):
    cfg = make_settings(
        tmp_path, demo_mode=True, seed_demo=True, seed_demo_cases=False, seed_password=PW
    )
    client = TestClient(create_app(settings=cfg, workspace=tmp_path))
    for email in ("manager@kycbot.test", "officer@kycbot.test", "owner@kycbot.test"):
        response = client.post("/api/auth/login", json={"email": email, "password": PW})
        assert response.status_code == 200
        headers = {"Authorization": f"Bearer {response.json()['token']}"}
        assert client.get("/api/applications", headers=headers).json() == []


def test_required_persistence_rejects_local_fallback(tmp_path):
    cfg = make_settings(tmp_path, require_persistence=True)
    with pytest.raises(RuntimeError, match="Persistent mode requires Supabase"):
        create_app(settings=cfg, workspace=tmp_path)


def test_two_processes_seeding_at_once_do_not_crash_each_other(tmp_path, monkeypatch):
    """The API and the worker start together: the second to insert an account must carry on."""
    cfg = make_settings(
        tmp_path, demo_mode=True, seed_demo=True, seed_demo_cases=False, seed_password=PW
    )
    from finai.auth.repo import SqliteUserRepository

    real, seen = SqliteUserRepository.by_email, set()

    def late(self, email):
        if email not in seen:  # the other process inserts right after this look-up
            seen.add(email)
            return None
        return real(self, email)

    create_app(settings=cfg, workspace=tmp_path)
    monkeypatch.setattr(SqliteUserRepository, "by_email", late)
    create_app(settings=cfg, workspace=tmp_path)
    assert len(seen) == 3
