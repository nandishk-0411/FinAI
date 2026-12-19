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
