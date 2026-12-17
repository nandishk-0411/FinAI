"""Shared test helpers: a settings object and real sign-ups instead of the old demo ids."""

from finai.config import Settings

OFFICER_CODE = "OFFICER-INVITE-TEST"
PW = "Str0ng-Passw0rd!"


def make_settings(tmp_path, **kw) -> Settings:
    return Settings(
        uploads_dir=tmp_path / "uploads", officer_invite=OFFICER_CODE, jwt_secret="t" * 48, **kw
    )


def signup(client, kind="client", email="client@example.com", name="Test User", **extra):
    body = {
        "full_name": name,
        "email": email,
        "password": PW,
        "account_type": kind,
        "organization": "Lakeshore Branch",
        "invite_code": OFFICER_CODE if kind == "officer" else None,
        **extra,
    }
    r = client.post("/api/auth/register", json=body)
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


def with_users(client):
    """Attach auth headers: client.C, client.C2 (another client) and client.O (officer)."""
    client.C = signup(client, "client", "client@example.com", "Asha Client")
    client.C2 = signup(client, "client", "other@example.com", "Ravi Other")
    client.O = signup(client, "officer", "officer@example.com", "Meera Officer")
    return client
