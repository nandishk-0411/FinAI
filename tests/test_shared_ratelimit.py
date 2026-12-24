"""Shared (database-backed) rate limiting across separate backend instances.

Two `PgDatabase` objects stand in for two serverless instances: separate connections, no shared
in-process state. Skipped when the optional `pgserver` dev dependency is not installed.
"""

import threading
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from tests.api.apihelp import make_settings

pgserver = pytest.importorskip("pgserver")

from finai import ratelimit  # noqa: E402
from finai.api.app import create_app  # noqa: E402
from finai.db import Database, PgDatabase  # noqa: E402
from finai.ratelimit import SharedLimiter  # noqa: E402

MIG = Path(__file__).parents[1] / "supabase" / "migrations"
SECRET = "r" * 48
CSRF = {"x-kycbot-csrf": "1"}


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    srv = pgserver.get_server(tmp_path_factory.mktemp("pgrl"), cleanup_mode="stop")
    yield srv
    srv.cleanup()


@pytest.fixture()
def url(server):
    server.psql("drop schema public cascade; create schema public;")
    # Supabase has these roles; create them so the migration's revokes are exercised for real.
    server.psql(
        "do $$ begin "
        "if not exists (select 1 from pg_roles where rolname='anon') then create role anon nologin; end if; "
        "if not exists (select 1 from pg_roles where rolname='authenticated') then create role authenticated nologin; end if; "
        "end $$; grant usage on schema public to anon, authenticated;"
    )
    for f in sorted(MIG.glob("*.sql")):
        server.psql(f.read_text(encoding="utf-8").split("-- private bucket")[0])
    return server.get_uri()


def two_instances(url):
    return SharedLimiter(PgDatabase(url), SECRET), SharedLimiter(PgDatabase(url), SECRET)


# ---- counters ---------------------------------------------------------------------------
def test_counter_is_shared_and_atomic_across_instances_under_concurrency(url):
    a, b = two_instances(url)
    allowed, lock = [], threading.Lock()

    def worker(limiter):
        for _ in range(20):
            v = limiter.hit("signin", "203.0.113.9", 30, 60)
            with lock:
                allowed.append(v.allowed)

    threads = [threading.Thread(target=worker, args=(x,)) for x in (a, b, a, b)]  # 80 attempts
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(allowed) == 80 and sum(allowed) == 30  # exactly the limit, never over


def test_buckets_and_keys_are_independent(url):
    a, b = two_instances(url)
    for _ in range(30):
        assert a.hit("signin", "1.1.1.1", 30, 60).allowed
    assert not b.hit("signin", "1.1.1.1", 30, 60).allowed  # the other instance sees it
    assert b.hit("signin", "2.2.2.2", 30, 60).allowed  # another client is unaffected
    assert b.hit("refresh_ip", "1.1.1.1", 120, 60).allowed  # another bucket is unaffected


def test_denial_reports_retry_after_within_the_window(url):
    a, _ = two_instances(url)
    for _ in range(3):
        a.hit("signin", "9.9.9.9", 3, 30)
    v = a.hit("signin", "9.9.9.9", 3, 30)
    assert not v.allowed and 1 <= v.retry_after <= 30


def test_counter_expires_and_old_rows_are_cleaned(url, monkeypatch):
    monkeypatch.setattr("finai.ratelimit.CLEANUP_CHANCE", 0)  # else a hit sometimes cleans first
    a, b = two_instances(url)
    for _ in range(2):
        a.hit("signin", "5.5.5.5", 2, 1)
    assert not a.hit("signin", "5.5.5.5", 2, 1).allowed
    time.sleep(2.2)  # the previous window's share has fully slid out
    assert b.hit("signin", "5.5.5.5", 2, 1).allowed  # a fresh budget
    time.sleep(2.2)  # rows expire two windows after they start
    assert a.cleanup() >= 1
    stale = PgDatabase(url).run(
        "select count(*) as n from rate_limits where expires_at < extract(epoch from now())::bigint - 1"
    )
    assert stale[0]["n"] == 0


def test_raw_identifiers_are_not_stored(url):
    a, _ = two_instances(url)
    a.hit("signin", "198.51.100.77", 5, 60)
    rows = PgDatabase(url).run("select bucket, key from rate_limits")
    assert rows and "198.51.100.77" not in str(rows)


def test_table_is_unreachable_for_anon_and_authenticated_roles(url):
    import psycopg

    stmts = (
        "select 1 from public.rate_limits",
        "insert into public.rate_limits(bucket,key,window_start,hits,expires_at) "
        "values('x','y',0,1,0)",
        "update public.rate_limits set hits=0",
        "delete from public.rate_limits",
    )
    for role in ("anon", "authenticated"):
        for stmt in stmts:
            with psycopg.connect(url, autocommit=True) as c:
                c.execute(f"set role {role}")
                with pytest.raises(psycopg.errors.InsufficientPrivilege):
                    c.execute(stmt)
    # RLS is on as well, so a future grant alone would still show nothing
    on = PgDatabase(url).run(
        "select relrowsecurity as on from pg_class where relname='rate_limits'"
    )
    assert on[0]["on"] is True


# ---- failure policy ---------------------------------------------------------------------
def test_database_failure_degrades_to_a_local_limit_never_to_unlimited(url, caplog):
    class Broken:
        is_pg = True

        def run(self, *a, **k):
            raise RuntimeError("db down: secret-connection-detail")

    lim = SharedLimiter(Broken(), SECRET)
    results = [lim.hit("signin", "7.7.7.7", 5, 60) for _ in range(8)]
    assert [r.allowed for r in results] == [True] * 5 + [False] * 3  # still limited, per instance
    assert results[-1].retry_after >= 1
    assert "secret-connection-detail" not in caplog.text  # the error text is never logged


def test_sqlite_backend_works_for_local_development(tmp_path):
    lim = SharedLimiter(Database(str(tmp_path / "rl.db")), SECRET)
    assert [lim.hit("signin", "k", 3, 60).allowed for _ in range(5)] == [True] * 3 + [False] * 2


# ---- the application, two instances over one database -----------------------------------
def make_app(url, tmp_path, name):
    cfg = make_settings(tmp_path / name)
    cfg.jwt_secret = SECRET
    cfg.google_only = True  # production mode: password sign-in answers 403 after the limiter runs
    return TestClient(create_app(settings=cfg, db=PgDatabase(url), workspace=tmp_path / name))


def login(c, i, headers=None):
    return c.post(
        "/api/auth/login", json={"email": f"u{i}@example.com", "password": "x"}, headers=headers
    )


def test_sign_in_cap_holds_across_instances_with_retry_after(url, tmp_path, monkeypatch):
    monkeypatch.setitem(ratelimit.LIMITS, "signin", (10, 60))
    a, b = make_app(url, tmp_path, "a"), make_app(url, tmp_path, "b")
    codes = [login(a if i % 2 else b, i).status_code for i in range(10)]
    assert 429 not in codes
    r = login(a, 99)
    assert r.status_code == 429 and 1 <= int(r.headers["retry-after"]) <= 60
    assert login(b, 100).status_code == 429  # the other instance enforces the same budget


def test_refresh_budget_is_independent_of_sign_in(url, tmp_path, monkeypatch):
    monkeypatch.setitem(ratelimit.LIMITS, "signin", (3, 60))
    a, b = make_app(url, tmp_path, "a"), make_app(url, tmp_path, "b")
    for i in range(4):
        login(a, i)
    assert login(b, 9).status_code == 429
    b.cookies.clear()
    assert b.post("/api/auth/refresh", headers=CSRF).status_code == 401  # not 429


def test_one_session_cannot_hammer_refresh_but_other_sessions_on_the_same_ip_can(
    url, tmp_path, monkeypatch
):
    monkeypatch.setitem(ratelimit.LIMITS, "refresh_session", (5, 60))
    a, b = make_app(url, tmp_path, "a"), make_app(url, tmp_path, "b")

    def refresh(c, cookie):
        c.cookies.clear()
        c.cookies.set("kycbot_rt", cookie, path="/api/auth")
        return c.post("/api/auth/refresh", headers=CSRF).status_code

    codes = [refresh(a if i % 2 else b, "one-cookie") for i in range(8)]
    assert codes[:5] == [401] * 5 and codes[5:] == [429] * 3
    assert refresh(a, "another-browser-same-office") == 401  # a shared office is not locked out


def test_random_cookies_cannot_bypass_the_ip_budget(url, tmp_path, monkeypatch):
    monkeypatch.setitem(ratelimit.LIMITS, "refresh_ip", (6, 60))
    a = make_app(url, tmp_path, "a")
    codes = []
    for i in range(9):
        a.cookies.clear()
        a.cookies.set("kycbot_rt", f"rotating-{i}", path="/api/auth")
        codes.append(a.post("/api/auth/refresh", headers=CSRF).status_code)
    assert codes[:6] == [401] * 6 and codes[6:] == [429] * 3


def test_forwarding_headers_cannot_choose_a_bucket(url, tmp_path, monkeypatch):
    monkeypatch.delenv("VERCEL", raising=False)
    monkeypatch.setitem(ratelimit.LIMITS, "signin", (5, 60))
    a = make_app(url, tmp_path, "a")
    codes = [
        login(
            a, i, {"x-forwarded-for": f"203.0.113.{i}", "x-vercel-forwarded-for": f"198.51.100.{i}"}
        ).status_code
        for i in range(7)
    ]
    assert codes[5:] == [429, 429]  # spoofed headers are ignored off Vercel


def test_on_vercel_the_platform_address_separates_visitors(url, tmp_path, monkeypatch):
    monkeypatch.setenv("VERCEL", "1")
    monkeypatch.setitem(ratelimit.LIMITS, "signin", (5, 60))
    a, b = make_app(url, tmp_path, "a"), make_app(url, tmp_path, "b")
    office = {"x-vercel-forwarded-for": "203.0.113.50"}
    other = {"x-vercel-forwarded-for": "203.0.113.51"}
    assert [login(a if i % 2 else b, i, office).status_code for i in range(6)][-1] == 429
    assert (
        login(a, 70, other).status_code == 403
    )  # a different visitor is not limited (password sign-in is off)
    # a client-supplied x-forwarded-for cannot rename the visitor on Vercel either
    spoof = {**office, "x-forwarded-for": "8.8.8.8"}
    assert login(b, 71, spoof).status_code == 429


def test_the_counter_failing_does_not_take_sign_in_down(url, tmp_path, monkeypatch):
    monkeypatch.setitem(ratelimit.LIMITS, "signin", (4, 60))
    a = make_app(url, tmp_path, "a")

    def boom(*args, **kwargs):
        raise RuntimeError("counter unavailable")

    monkeypatch.setattr(SharedLimiter, "_shared_hit", boom)  # only the counter fails, not the app
    codes = [login(a, i).status_code for i in range(6)]
    assert 500 not in codes and codes[:4] == [403] * 4 and codes[4:] == [429, 429]


# ---- per-user budgets (identity from a verified session, not from the client) -----------
def test_signed_in_users_have_their_own_budget_whatever_the_address(tmp_path, monkeypatch):
    from tests.api.apihelp import signup

    monkeypatch.setitem(ratelimit.LIMITS, "user_write", (3, 60))
    c = TestClient(create_app(settings=make_settings(tmp_path), seed=False))
    one = signup(c, "client", "one@example.com")
    two = signup(c, "client", "two@example.com")
    ids = {}
    for name, h in (("one", one), ("two", two)):
        ids[name] = c.post(
            "/api/applications", headers=h, json={"business_name": f"{name} Traders"}
        ).json()["id"]

    def analyze(h, app_id):
        return c.post(f"/api/applications/{app_id}/analyze", headers=h)

    codes = [analyze(one, ids["one"]).status_code for _ in range(5)]
    assert 429 not in codes[:3] and codes[3:] == [429, 429]
    r = analyze(one, ids["one"])
    assert r.status_code == 429 and int(r.headers["retry-after"]) >= 1
    assert analyze(two, ids["two"]).status_code != 429  # another user is unaffected
    assert (
        c.post(f"/api/applications/{ids['one']}/analyze").status_code == 401
    )  # anonymous: no bucket


def test_one_person_cannot_use_up_the_model_for_everybody(tmp_path, monkeypatch):
    from tests.api.apihelp import signup

    monkeypatch.setitem(ratelimit.LIMITS, "user_ai", (3, 60))
    c = TestClient(create_app(settings=make_settings(tmp_path), seed=False))
    owner = signup(c, "client", "one@example.com")
    officers = [signup(c, "officer", f"{n}@example.com") for n in ("a", "b", "c")]
    for paths, who, other in (
        (["/api/owner/applications/APP-0/chat"], owner, officers[2]),
        (
            ["/api/officer/cases/APP-0/copilot", "/api/officer/cases/APP-0/report/refresh"],
            officers[0],
            officers[1],
        ),
    ):
        codes = [
            c.post(paths[i % len(paths)], headers=who, json={"message": "What is missing?"})
            for i in range(5)
        ]
        assert [r.status_code == 429 for r in codes] == [False] * 3 + [True] * 2
        r = c.post(paths[0], headers=other, json={"message": "What is missing?"})
        assert r.status_code != 429  # another person is unaffected


def test_migration_is_idempotent_and_keeps_existing_counters(server, url):
    a, _ = two_instances(url)
    a.hit("signin", "4.4.4.4", 5, 60)
    sql = next(MIG.glob("*rate_limits.sql")).read_text(encoding="utf-8")
    server.psql(sql)  # applying it again must not fail or drop data
    n = PgDatabase(url).run("select count(*) as n from rate_limits")
    assert n[0]["n"] == 1
