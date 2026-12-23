import threading
from datetime import UTC, datetime, timedelta

from finai.ai.jobs import JobQueue, requeue_application
from finai.db import Database


class Clock:
    def __init__(self):
        self.t = datetime(2026, 12, 21, 12, 0, tzinfo=UTC)

    def __call__(self):
        return self.t

    def advance(self, s):
        self.t += timedelta(seconds=s)


def mk(**kw):
    ck = Clock()
    return JobQueue(Database(":memory:"), clock=ck, **kw), ck


def test_duplicate_enqueue_is_idempotent():
    q, _ = mk()
    a, created_a = q.enqueue("APP-1", "doc-1", 1, "sha-x")
    b, created_b = q.enqueue("APP-1", "doc-1", 1, "sha-x")
    assert a == b and created_a and not created_b
    assert q.stats()["queued"] == 1
    # a different file version is a different job
    assert q.enqueue("APP-1", "doc-1", 2, "sha-y")[1]


def test_claim_is_exclusive_and_ordered():
    q, _ = mk()
    ids = [q.enqueue("A", f"d{i}", 1, f"s{i}")[0] for i in range(3)]
    got = [q.claim("w1")["id"], q.claim("w2")["id"], q.claim("w3")["id"]]
    assert got == ids and q.claim("w4") is None


def test_a_big_case_does_not_hold_up_a_small_one():
    q, ck = mk()
    for i in range(20):
        q.enqueue("BIG", f"b{i}", 1, f"b{i}")
    ck.advance(1)
    q.enqueue("SMALL", "s0", 1, "s0")
    order = []
    while j := q.claim("w"):
        ck.advance(20)
        q.succeed(j["id"], "w")
        order.append(j["document_id"])
    assert order[:4] == ["b0", "s0", "b1", "b2"] and len(order) == 21


def test_concurrent_workers_never_share_a_job():
    q, _ = mk()
    for i in range(40):
        q.enqueue("A", f"d{i}", 1, f"s{i}")
    seen, lock = [], threading.Lock()

    def work(name):
        while j := q.claim(name):
            with lock:
                seen.append(j["id"])

    ts = [threading.Thread(target=work, args=(f"w{i}",)) for i in range(8)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert len(seen) == 40 and len(set(seen)) == 40


def test_crashed_worker_job_is_recovered_after_lease_expiry():
    q, ck = mk(lease_seconds=60)
    q.enqueue("A", "d", 1, "s")
    j1 = q.claim("dead-worker")
    assert q.claim("w2") is None  # lease still valid
    ck.advance(61)  # worker crashed; nobody renewed
    j2 = q.claim("w2")
    assert j2["id"] == j1["id"] and j2["attempts"] == 2


def test_stale_worker_is_fenced_out_after_takeover():
    q, ck = mk(lease_seconds=60)
    q.enqueue("A", "d", 1, "s")
    j = q.claim("old")
    ck.advance(61)
    q.claim("new")
    assert not q.heartbeat(j["id"], "old") and not q.succeed(j["id"], "old")
    assert q.fail(j["id"], "old", "x", "y") == ""
    assert q.succeed(j["id"], "new")


def test_heartbeat_extends_lease():
    q, ck = mk(lease_seconds=60)
    q.enqueue("A", "d", 1, "s")
    j = q.claim("w")
    ck.advance(50)
    assert q.heartbeat(j["id"], "w")
    ck.advance(50)
    assert q.claim("other") is None  # 100s in, but renewed at 50


def test_retries_back_off_then_route_to_human_after_three():
    q, ck = mk()
    q.enqueue("A", "d", 1, "s")
    for _attempt in (1, 2):
        j = q.claim("w")
        assert q.fail(j["id"], "w", "timeout", "slow") == "queued"
        assert q.claim("w") is None  # backoff: not yet
        ck.advance(600)
    j = q.claim("w")
    assert j["attempts"] == 3
    assert q.fail(j["id"], "w", "timeout", "slow") == "needs_human"
    assert q.claim("w") is None and q.stats()["needs_human"] == 1


def test_non_retryable_goes_straight_to_human():
    q, _ = mk()
    q.enqueue("A", "d", 1, "s")
    j = q.claim("w")
    assert q.fail(j["id"], "w", "privacy_blocked", "x", retryable=True) == "needs_human"


def test_repeated_crashes_exhaust_attempts_to_human():
    q, ck = mk(lease_seconds=10)
    q.enqueue("A", "d", 1, "s")
    for _ in range(3):
        assert q.claim("crashy")
        ck.advance(11)
    assert q.claim("w") is None
    assert q.for_application("A")[0]["status"] == "needs_human"


def test_checkpoint_stage_is_durable_and_validated():
    import pytest

    q, _ = mk()
    q.enqueue("A", "d", 1, "s")
    j = q.claim("w")
    assert q.checkpoint(j["id"], "w", "privacy_check", {"x": 1})
    assert q.for_application("A")[0]["stage"] == "privacy_check"
    with pytest.raises(ValueError):
        q.checkpoint(j["id"], "w", "made_up")


def test_failure_detail_is_truncated_and_requeue():
    q, _ = mk()
    q.enqueue("A", "d", 1, "s")
    j = q.claim("w")
    q.fail(j["id"], "w", "privacy_blocked", "z" * 999, retryable=False)
    assert len(q.for_application("A")[0]["failure_detail"]) <= 200
    assert requeue_application(q, "A") == 1 and q.stats()["queued"] == 1


def test_a_planned_stop_hands_the_paper_back_without_using_an_attempt():
    q, _ = mk()
    q.enqueue("A", "d", 1, "s")
    for _ in range(5):  # more often than the attempts allowed
        assert q.claim("w")["attempts"] == 1
        assert q.hand_back("somebody-else") == 0
        assert q.hand_back("w") == 1
    assert q.stats()["queued"] == 1
