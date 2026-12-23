"""A real worker process is killed half way through a file; a new process finishes the job."""

import os
import subprocess
import sys
import time

from tests.ai import synth
from tests.ai.conftest import new_case, upload, world  # noqa: F401

START = """
import sys, time
from finai.ai import worker
if sys.argv[1] == "stuck":
    def never(*a, **k):
        print("READING", flush=True)
        time.sleep(600)
    worker.read_document = never
worker.main()
"""


def start(world, how):  # noqa: F811
    cfg = world.svc.cfg
    env = os.environ | {
        "FINAI_DB_PATH": str(cfg.db_path),
        "FINAI_UPLOADS_DIR": str(cfg.uploads_dir),
        "FINAI_JWT_SECRET": "r" * 48,
        "FINAI_DEMO_MODE": "1",
        "FINAI_AI_PIPELINE": "1",
        "FINAI_AI_EXTERNAL": "0",
        "FINAI_PARSER": "legacy",
        "FINAI_SEED_DEMO": "0",
        "FINAI_SEED_DEMO_CASES": "0",
        "FINAI_REQUIRE_PERSISTENCE": "0",
        "FINAI_LLM_PROVIDER": "",
        "SUPABASE_URL": "",
        "PYTHONPATH": os.pathsep.join(p for p in sys.path if p),
    }
    return subprocess.Popen(
        [sys.executable, "-c", START, how], env=env, stdout=subprocess.PIPE, text=True
    )


def wait_for(check, seconds=60):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if got := check():
            return got
        time.sleep(0.3)
    raise AssertionError("it did not happen in time")


def test_a_killed_worker_loses_nothing(world):  # noqa: F811
    aid = new_case(world)
    doc = upload(world, aid, "gst.pdf", synth.digital_pdf([synth.GST_LINES]))
    db = world.svc.db

    def job():
        return dict(db.run("SELECT * FROM processing_jobs WHERE document_id=?", (doc["id"],))[0])

    first = start(world, "stuck")
    second = None
    try:
        wait_for(lambda: "READING" in first.stdout.readline())
        assert job()["status"] == "running"
        first.kill()
        first.wait(10)
        assert job()["status"] == "running"  # nobody has told the queue anything
        # the lease runs out (moved forward here instead of waiting for it)
        db.run("UPDATE processing_jobs SET lease_expires_at='2020-01-01T00:00:00+00:00'")
        second = start(world, "normal")
        wait_for(lambda: job()["status"] == "succeeded")
    finally:
        for p in (first, second):
            if p is not None and p.poll() is None:
                p.kill()
                p.wait(10)
    done = job()
    assert done["attempts"] == 2
    n = db.run("SELECT COUNT(*) AS n FROM document_extractions WHERE document_id=?", (doc["id"],))
    assert n[0]["n"] == 1


def test_the_loop_shows_it_is_alive(world, tmp_path, monkeypatch):  # noqa: F811
    from tests.ai.conftest import make_worker

    mark = tmp_path / "alive"
    monkeypatch.setenv("FINAI_ALIVE_FILE", str(mark))
    make_worker(world).run_once()
    assert mark.exists()


def test_a_long_paper_does_not_make_the_reader_look_stopped(world):  # noqa: F811
    from tests.ai.conftest import make_worker

    from finai.ai import worker as wk

    w, db = make_worker(world), world.svc.db
    w.heartbeat()
    old = "2026-01-01T00:00:00+00:00"

    def seen():
        db.run("UPDATE worker_heartbeats SET last_seen=?", (old,))
        w.pulse()
        return db.run("SELECT last_seen FROM worker_heartbeats")[0]["last_seen"]

    assert seen() > old  # busy with one paper: still reports in
    w.progress -= wk.STUCK_SECONDS + 1
    assert seen() == old  # hangs: goes silent, so people and the health check notice
