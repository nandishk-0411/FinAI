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
    assert client.get("/assets/app.js").status_code == 200
    assert client.get("/api/health").json() == {"ok": True}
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
