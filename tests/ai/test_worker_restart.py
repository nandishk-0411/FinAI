"""A real worker process is killed half way through a file; a new process finishes the job."""

import os
import subprocess
import sys
import time

import pytest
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


@pytest.mark.skipif(sys.platform == "win32", reason="the reader runs on Linux; so does this signal")
def test_a_planned_stop_gives_the_paper_back_at_once(world):  # noqa: F811
    aid = new_case(world)
    doc = upload(world, aid, "gst.pdf", synth.digital_pdf([synth.GST_LINES]))
    p = start(world, "stuck")
    try:
        wait_for(lambda: "READING" in p.stdout.readline())
        p.terminate()  # what `docker stop` sends
        assert p.wait(15) == 0
    finally:
        if p.poll() is None:
            p.kill()
    job = world.svc.db.run("SELECT * FROM processing_jobs WHERE document_id=?", (doc["id"],))[0]
    assert (job["status"], job["attempts"], job["lease_owner"]) == ("queued", 0, None)


def test_a_stuck_reader_does_not_get_its_attempt_back(world):  # noqa: F811
    from finai.ai.jobs import JobQueue
    from finai.ai.worker import STUCK_SECONDS, PipelineWorker

    upload(world, new_case(world), "gst.pdf", synth.digital_pdf([synth.GST_LINES]))
    w = PipelineWorker(world.svc, JobQueue(world.svc.db))
    assert w.q.claim(w.worker_id)["attempts"] == 1
    w.progress = time.monotonic() - STUCK_SECONDS - 1
    assert w.stopping() == 0
    w._alive()
    assert w.stopping() == 1


def test_a_reader_that_has_grown_ends_between_papers_but_never_for_ever(tmp_path):
    from finai.ai import worker

    f = tmp_path / "status"
    f.write_text("Name:\tpython\nVmRSS:\t 2097152 kB\nVmSwap:\t 1048576 kB\n")
    assert worker.memory_mb(str(f)) == 3072
    assert worker.memory_mb(str(tmp_path / "missing")) == 0
    assert worker.worn_out(3, 3072, 2900)
    assert not worker.worn_out(2, 3072, 2900)  # some work first
    assert not worker.worn_out(9, 2000, 2900)
    assert not worker.worn_out(9, 9999, 0)  # off unless the machine sets a limit
    worker.tidy_memory()


def test_a_blocked_case_is_never_read_whatever_its_owner_uploads(monkeypatch, world):  # noqa: F811
    from tests.ai import synth
    from tests.ai.conftest import make_worker, new_case, upload

    blocked, other = new_case(world), new_case(world, world.owner2, "Other Traders")
    pdf = synth.digital_pdf([synth.GST_LINES])
    upload(world, blocked, "a.pdf", pdf)
    upload(world, other, "b.pdf", pdf, headers=world.owner2)
    monkeypatch.setenv("FINAI_HOLD_CASES", blocked)
    w = make_worker(world)
    w.drain()
    db = world.svc.db
    read = lambda: {r["application_id"] for r in db.run("select * from document_extractions")}  # noqa: E731
    assert read() == {other}
    monkeypatch.delenv("FINAI_HOLD_CASES")
    w.drain()
    assert read() == {blocked, other}
