"""The additional manager bootstrap is demo-only and does not grant roles via signup."""

from fastapi.testclient import TestClient
from tests.api.apihelp import PW, make_settings

from finai.api.app import create_app
from finai.auth.security import hash_password


def test_extra_demo_manager_can_log_in(monkeypatch, tmp_path):
    email = "additional-manager@example.com"
    password = "Independent-Demo1!"
    monkeypatch.setenv("FINAI_DEMO_MANAGER_EMAIL", email)
    monkeypatch.setenv("FINAI_DEMO_MANAGER_PASSWORD_HASH", hash_password(password))
    cfg = make_settings(tmp_path, demo_mode=True, seed_demo=True, seed_password=PW)
    client = TestClient(create_app(settings=cfg, workspace=tmp_path))
    response = client.post("/api/auth/login", json={"email": email, "password": password})
    assert response.status_code == 200
    headers = {"Authorization": f"Bearer {response.json()['token']}"}
    assert client.get("/api/manager/system", headers=headers).status_code == 200
    original = client.post(
        "/api/auth/login", json={"email": "manager@kycbot.test", "password": PW}
    )
    assert original.status_code == 200


def test_extra_demo_manager_not_created_outside_demo(monkeypatch, tmp_path):
    email = "additional-manager@example.com"
    monkeypatch.setenv("FINAI_DEMO_MANAGER_EMAIL", email)
    monkeypatch.setenv("FINAI_DEMO_MANAGER_PASSWORD_HASH", hash_password(PW))
    cfg = make_settings(tmp_path, demo_mode=False, seed_demo=True, seed_password=PW)
    app = create_app(settings=cfg, workspace=tmp_path)
    assert app.state.auth.users.by_email(email) is None
