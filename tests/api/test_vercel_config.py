import pytest
from fastapi.testclient import TestClient

from finai.api.app import create_app
from finai.config import ROOT, Settings


def test_frontend_and_api_share_origin(tmp_path):
    frontend = tmp_path / "dist"
    frontend.mkdir()
    (frontend / "index.html").write_text("<html>KYCBOT</html>", encoding="utf-8")
    (frontend / "assets").mkdir()
    (frontend / "assets" / "app.js").write_text("console.log('KYCBOT')", encoding="utf-8")
    client = TestClient(create_app(frontend_dir=frontend))
    assert "KYCBOT" in client.get("/").text
    built = client.get("/assets/app.js")  # its name carries a fingerprint, so it is kept for good
    assert built.status_code == 200 and "immutable" in built.headers["cache-control"]
    missing = client.get("/assets/gone.js")
    assert missing.status_code == 404 and "immutable" not in missing.headers.get(
        "cache-control", ""
    )
    assert client.get("/").headers["cache-control"] == "no-store"
    assert client.get("/api/health").json()["ok"] is True
    assert client.get("/api/profile").status_code == 401


def test_vercel_uses_writable_instance_local_paths(monkeypatch, tmp_path):
    monkeypatch.setenv("VERCEL", "1")
    monkeypatch.setenv("FINAI_DEMO_MODE", "1")
    monkeypatch.delenv("FINAI_DB_PATH", raising=False)
    monkeypatch.delenv("FINAI_UPLOADS_DIR", raising=False)
    monkeypatch.setattr("finai.config.tempfile.gettempdir", lambda: str(tmp_path))
    cfg = Settings.from_env()
    assert cfg.db_path == str(tmp_path / "finai" / "finai.db")
    assert cfg.uploads_dir == tmp_path / "finai" / "uploads"
    monkeypatch.setenv("VERCEL", "0")
    cfg = Settings.from_env()
    assert cfg.db_path == str(ROOT / "data" / "finai.db")


def test_local_signing_key_survives_restart(monkeypatch, tmp_path):
    """No FINAI_JWT_SECRET locally: the key is kept on disk so a restart keeps sessions alive."""
    monkeypatch.setattr("finai.config.ROOT", tmp_path)
    monkeypatch.delenv("FINAI_JWT_SECRET", raising=False)
    monkeypatch.setenv("VERCEL", "0")
    first, second = Settings.from_env(), Settings.from_env()
    assert first.jwt_secret == second.jwt_secret
    assert first.secret_source == "file"
    assert (tmp_path / "data" / ".jwt_secret").read_text(encoding="utf-8") == first.jwt_secret


def test_env_key_wins_and_vercel_never_writes_a_key_file(monkeypatch, tmp_path):
    monkeypatch.setattr("finai.config.ROOT", tmp_path)
    monkeypatch.setattr("finai.config.tempfile.gettempdir", lambda: str(tmp_path / "tmp"))
    monkeypatch.setenv("FINAI_JWT_SECRET", "from-env")
    assert Settings.from_env().secret_source == "env"
    monkeypatch.delenv("FINAI_JWT_SECRET")
    monkeypatch.setenv("VERCEL", "1")
    with pytest.warns(RuntimeWarning):
        cfg = Settings.from_env()
    assert cfg.secret_source == "random"
    assert not list(tmp_path.rglob(".jwt_secret"))
