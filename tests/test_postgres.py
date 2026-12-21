"""The same workflow on a real Postgres (pgserver), including cross-instance concurrency.

Two `PgDatabase` objects stand in for two serverless instances: separate connections, no shared
in-process lock. Skipped when the optional `pgserver` dev dependency is not installed.
"""

import threading
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from tests.api.apihelp import OFFICER_CODE, PW, make_settings

pgserver = pytest.importorskip("pgserver")

from finai.api.app import create_app  # noqa: E402
from finai.audit import AuditLog  # noqa: E402
from finai.db import PgDatabase  # noqa: E402

MIG = Path(__file__).parents[1] / "supabase" / "migrations"
APPS = Path(__file__).parents[1] / "data" / "synthetic_apps" / "packet_07_messy_invoice"


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    srv = pgserver.get_server(tmp_path_factory.mktemp("pg"), cleanup_mode="stop")
    yield srv
    srv.cleanup()


@pytest.fixture()
def url(server):
    server.psql("drop schema public cascade; create schema public;")
    for f in sorted(MIG.glob("*.sql")):
        sql = f.read_text(encoding="utf-8").split("-- private bucket")[0]  # no Storage locally
        server.psql(sql)
    return server.get_uri()


def instance(url, tmp_path, name):
    cfg = make_settings(tmp_path / name)
    cfg.jwt_secret = "p" * 48
    return TestClient(create_app(settings=cfg, db=PgDatabase(url), workspace=tmp_path / name))


def register(c, kind, email, code=None):
    return c.post(
        "/api/auth/register",
        json={
            "full_name": "Test Person",
            "email": email,
            "password": PW,
            "account_type": kind,
            "organization": "Org",
            "invite_code": code,
        },
    )


def hdr(r):
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


def test_full_workflow_on_postgres(url, tmp_path):
    a = instance(url, tmp_path, "a")
    owner = hdr(register(a, "owner", "o@example.com"))
    officer = hdr(register(a, "officer", "f@example.com", OFFICER_CODE))
    aid = a.post(
        "/api/applications", headers=owner, json={"business_name": "Sample Traders"}
    ).json()["id"]
    for n in ("invoice_handwritten.txt", "partnership_deed.txt"):
        r = a.post(
            f"/api/applications/{aid}/documents",
            headers=owner,
            files={"file": (n, (APPS / n).read_bytes(), "text/plain")},
        )
        assert r.status_code == 200, r.text
    assert a.post(f"/api/applications/{aid}/analyze", headers=owner).status_code == 200
    # a second instance (new connection, new process state) sees the same rows
    b = instance(url, tmp_path, "b")
    ob = hdr(b.post("/api/auth/login", json={"email": "o@example.com", "password": PW}))
    view = b.get(f"/api/applications/{aid}", headers=ob).json()
    assert view["reviewed"] is True and len(view["documents"]) == 2
    assert {d["stage"] for d in view["documents"]} == {"needs_attention", "ready_for_officer"}
    full = b.get(f"/api/applications/{aid}", headers=officer).json()
    assert full["smart"]["overall"] and full["client"]["client_name"] == "Test Person"
    ok = b.post(
        f"/api/officer/applications/{aid}/decision",
        headers=officer,
        json={"decision": "REQUEST_RESCAN", "reason": "Please send the invoice again."},
    )
    assert ok.status_code == 200, ok.text
    assert (
        a.get(f"/api/applications/{aid}", headers=owner).json()["decision"]["outcome"]
        == "REQUEST_RESCAN"
    )
    assert a.app.state.audit.verify()["ok"]


def test_refresh_session_survives_a_new_instance(url, tmp_path):
    a = instance(url, tmp_path, "a")
    assert register(a, "owner", "o@example.com").status_code == 200
    b = instance(url, tmp_path, "b")
    b.cookies.update(a.cookies)
    r = b.post("/api/auth/refresh", headers={"X-KYCBOT-CSRF": "1"})
    assert r.status_code == 200 and r.json()["user"]["email"] == "o@example.com"


def test_single_use_invite_wins_exactly_once_across_instances(url, tmp_path):
    a, b = instance(url, tmp_path, "a"), instance(url, tmp_path, "b")
    mgr = a.app.state.auth.users.create("m@example.com", "Mgr", "x", "manager", "Org", None)
    code = a.app.state.auth.create_invite_code(mgr, "North", "credit_officer", 3)["code"]
    results, lock = [], threading.Lock()

    def go(i):
        r = register([a, b][i % 2], "officer", f"off{i}@example.com", code)
        with lock:
            results.append(r.status_code)

    ts = [threading.Thread(target=go, args=(i,)) for i in range(8)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert sorted(results) == [200] + [403] * 7
    users = a.app.state.auth.users.db.run("SELECT email FROM users WHERE role='officer'")
    assert len(users) == 1  # the losers' accounts rolled back, not left half-created


def test_audit_chain_stays_valid_under_concurrent_instances(url):
    dbs = [PgDatabase(url) for _ in range(3)]
    logs = [AuditLog(d) for d in dbs]
    ts = [
        threading.Thread(
            target=lambda i=i: [logs[i % 3].append(None, "x", "evt", str(i), {}) for _ in range(10)]
        )
        for i in range(6)
    ]
    [t.start() for t in ts]
    [t.join() for t in ts]
    chain = logs[0].verify()
    assert chain == {"ok": True, "entries": 60, "first_bad_id": None}


def test_tx_rolls_back_and_decision_seq_is_unique(url):
    db = PgDatabase(url)
    with pytest.raises(RuntimeError):
        with db.tx("t"):
            db.run("INSERT INTO system_settings(key,value) VALUES('k','v')")
            raise RuntimeError("boom")
    assert db.run("SELECT * FROM system_settings") == []
    other = PgDatabase(url)

    def decide(d, i):
        with d.tx("decision:APP-1"):
            d.run(
                "INSERT INTO decisions(packet_id,seq,decision,reason,officer,recorded_at) "
                "SELECT ?, COALESCE(MAX(seq),0)+1, ?, ?, ?, ? FROM decisions WHERE packet_id=?",
                ("APP-1", "APPROVE", "reason reason", f"o{i}", "now", "APP-1"),
            )

    ts = [threading.Thread(target=decide, args=([db, other][i % 2], i)) for i in range(10)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    seqs = sorted(r["seq"] for r in db.run("SELECT seq FROM decisions"))
    assert seqs == list(range(1, 11))


def test_rls_is_enabled_on_every_server_table(url):
    db = PgDatabase(url)
    rows = db.run(
        "SELECT relname FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace "
        "WHERE n.nspname='public' AND c.relkind='r' AND NOT c.relrowsecurity"
    )
    assert rows == []
    assert db.run("SELECT count(*) AS n FROM pg_policies WHERE schemaname='public'")[0]["n"] in (
        0,
        "0",
    )
