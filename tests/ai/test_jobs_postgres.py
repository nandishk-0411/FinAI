"""The durable queue on a real Postgres: SKIP LOCKED claims across separate connections."""

import threading
from pathlib import Path

import pytest

pgserver = pytest.importorskip("pgserver")

from finai.ai.jobs import JobQueue  # noqa: E402
from finai.db import PgDatabase  # noqa: E402

MIG = Path(__file__).parents[2] / "supabase" / "migrations"


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    srv = pgserver.get_server(tmp_path_factory.mktemp("pgq"), cleanup_mode="stop")
    yield srv
    srv.cleanup()


@pytest.fixture()
def url(server):
    server.psql("drop schema public cascade; create schema public;")
    for f in sorted(MIG.glob("*.sql")):
        server.psql(f.read_text(encoding="utf-8").split("-- private bucket")[0])
    server.psql(
        "insert into users(id,full_name,email,password_hash,role,organization) "
        "values('u1','O','o@example.com','x','owner','Org');"
        "insert into applications(id,owner_user_id,business_key,business_name,journey_type,status) "
        "values('A','u1','k','Test','full_onboarding','draft');"
    )
    for i in range(30):
        server.psql(
            f"insert into documents(id,application_id,owner_user_id,original_filename,storage_path,"
            f"mime_type,size_bytes,sha256) values('d{i}','A','u1','f{i}.pdf','p','application/pdf',1,'s{i}');"
        )
    return server.get_uri()


def test_two_instances_never_claim_the_same_job(url):
    q1, q2 = JobQueue(PgDatabase(url)), JobQueue(PgDatabase(url))
    for i in range(30):
        q1.enqueue("A", f"d{i}", 1, f"s{i}")
    assert q1.enqueue("A", "d0", 1, "s0")[1] is False  # idempotent across instances
    seen, lock = [], threading.Lock()

    def work(q, name):
        while j := q.claim(name):
            with lock:
                seen.append(j["id"])

    ts = [threading.Thread(target=work, args=(q, f"w{n}")) for n, q in enumerate([q1, q2, q1, q2])]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert len(seen) == 30 and len(set(seen)) == 30


def test_fencing_and_retry_on_postgres(url):
    q = JobQueue(PgDatabase(url))
    q.enqueue("A", "d0", 1, "s0")
    j = q.claim("w1")
    assert q.checkpoint(j["id"], "w1", "reading")
    assert not q.heartbeat(j["id"], "w2")  # not the lease owner
    assert q.fail(j["id"], "w1", "timeout", "slow") == "queued"
    assert q.stats()["queued"] == 1 and q.stats()["retries"] == 0
