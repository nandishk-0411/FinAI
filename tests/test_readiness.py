"""The readiness check, and the guard against mixing two Supabase projects."""

import base64
import json

import pytest
from tests.agentic.conftest import make_worker, world  # noqa: F401

from finai.api.app import create_app
from finai.config import Settings, mixed_projects

A, B = "a" * 20, "b" * 20


def key(ref):
    body = base64.urlsafe_b64encode(json.dumps({"ref": ref}).encode()).decode().rstrip("=")
    return f"head.{body}.sign"


def cfg(url=A, db=A, service=A, pooler=True):
    host = f"postgres.{db}:x@pool.example.com" if pooler else f"postgres:x@db.{db}.supabase.co"
    return Settings(
        supabase_url=f"https://{url}.supabase.co",
        database_url=f"postgresql://{host}:6543/postgres",
        supabase_key=key(service),
    )


def test_one_project_is_accepted_in_every_format():
    assert mixed_projects(cfg()) is None
    assert mixed_projects(cfg(pooler=False)) is None
    assert mixed_projects(Settings()) is None
    plain = Settings(supabase_url=f"https://{A}.supabase.co", supabase_key="sb_other_format")
    assert mixed_projects(plain) is None


@pytest.mark.parametrize("wrong", [{"db": B}, {"service": B}, {"url": B}, {"db": B, "pooler": 0}])
def test_a_value_from_another_project_stops_the_start(wrong, tmp_path):
    bad = cfg(**wrong)
    with pytest.raises(RuntimeError, match="different Supabase projects") as e:
        create_app(settings=bad, workspace=tmp_path)
    assert A not in str(e.value) and B not in str(e.value)  # names of settings only


def test_ready_reports_the_database_and_the_reader_and_nothing_else(world):  # noqa: F811
    r = world.get("/api/ready")
    assert r.status_code == 200
    assert r.json() == {"ready": True, "database": True, "document_reader": "not_running"}
    make_worker(world).heartbeat()
    assert world.get("/api/ready").json()["document_reader"] == "running"
    world.svc.db.run("UPDATE worker_heartbeats SET last_seen='2020-01-01T00:00:00+00:00'")
    assert world.get("/api/ready").json()["document_reader"] == "not_running"


def test_ready_is_503_when_the_database_is_gone(world, monkeypatch):  # noqa: F811
    def gone(*a, **k):
        raise OSError("secret-host refused")

    monkeypatch.setattr(world.svc.db, "run", gone)
    r = world.get("/api/ready")
    assert r.status_code == 503 and r.json()["ready"] is False and "secret-host" not in r.text
