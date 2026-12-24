"""The release's migrations on a real Postgres: fresh install, upgrade from production (82cd504),
data preserved, row level security, app compatibility and rollback to the old code's writes.

Supabase's `anon` and `authenticated` roles are recreated with the default table grants Supabase
gives them, so the permission checks mean something locally. Storage buckets are not available.
"""

import importlib.util
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient
from tests.ai import synth
from tests.ai.conftest import make_worker
from tests.api.apihelp import OFFICER_CODE, PW, make_settings

pgserver = pytest.importorskip("pgserver")

from finai.api.app import create_app  # noqa: E402
from finai.audit import AuditLog  # noqa: E402
from finai.db import PgDatabase  # noqa: E402

_spec = importlib.util.spec_from_file_location(
    "backup", Path(__file__).parents[1] / "scripts" / "backup.py"
)
backup = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(backup)

MIG = Path(__file__).parents[1] / "supabase" / "migrations"
PRODUCTION = (  # what 82cd504 has applied
    "0001_kycbot_schema.sql",
    "0002_sessions_and_progress.sql",
    "20261220093517_google_identities.sql",
    "20261221120000_rate_limits.sql",
)
SUPABASE_ROLES = """
do $$ begin
  if not exists (select 1 from pg_roles where rolname='anon') then create role anon nologin; end if;
  if not exists (select 1 from pg_roles where rolname='authenticated') then
    create role authenticated nologin; end if;
end $$;
grant usage on schema public to anon, authenticated;
alter default privileges in schema public grant all on tables to anon, authenticated;
"""


def every():
    return sorted(p.name for p in MIG.glob("*.sql"))


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    srv = pgserver.get_server(tmp_path_factory.mktemp("pgm"), cleanup_mode="stop")
    yield srv
    srv.cleanup()


@pytest.fixture()
def empty(server):
    server.psql("drop schema public cascade; create schema public;")
    server.psql(SUPABASE_ROLES)
    return server


def apply(server, names):
    for n in names:
        sql = (MIG / n).read_text(encoding="utf-8").split("-- private bucket")[0]
        server.psql(sql)


def rows(server, sql):
    return PgDatabase(server.get_uri()).run(sql)


def app_on(server, tmp_path, name, **over):
    cfg = make_settings(tmp_path / name, **over)
    cfg.jwt_secret = "p" * 48
    return TestClient(
        create_app(settings=cfg, db=PgDatabase(server.get_uri()), workspace=tmp_path / name)
    )


def register(c, kind, email, code=None):
    r = c.post(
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
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


def test_migration_versions_are_unique_and_ordered_after_production():
    versions = [n.split("_")[0] for n in every()]
    assert len(versions) == len(set(versions)), versions
    newest = max(n.split("_")[0] for n in PRODUCTION)
    assert all(n.split("_")[0] > newest for n in every() if n not in PRODUCTION)


def test_fresh_install_and_reapply_are_clean_and_every_table_is_locked_down(empty):
    apply(empty, every())
    apply(empty, [n for n in every() if n not in PRODUCTION])  # safe to run twice
    open_tables = rows(
        empty,
        "select c.relname from pg_class c join pg_namespace n on n.oid=c.relnamespace "
        "where n.nspname='public' and c.relkind='r' and not c.relrowsecurity",
    )
    assert [r["relname"] for r in open_tables] == []
    assert (
        rows(empty, "select count(*) as n from pg_policies where schemaname='public'")[0]["n"] == 0
    )


def test_browser_roles_hold_no_table_grants(empty):
    apply(empty, every())
    held = rows(
        empty,
        "select table_name from information_schema.role_table_grants "
        "where table_schema='public' and grantee in ('anon','authenticated')",
    )
    assert held == []
    db = PgDatabase(empty.get_uri())
    db.run("set role anon")
    with pytest.raises(Exception, match="permission denied"):
        db.run("select count(*) as n from users")


def test_browser_roles_can_read_and_write_nothing_even_with_table_grants(empty):
    apply(empty, every())
    # hand the grants back: row security alone must still hide everything
    empty.psql("grant all on all tables in schema public to anon, authenticated;")
    for table in ("users", "applications", "documents", "supervisor_runs", "copilot_messages"):
        empty.psql(f"set role anon; select count(*) from public.{table}; reset role;")
    db = PgDatabase(empty.get_uri())
    db.run("insert into worker_heartbeats(worker_id,last_seen,jobs_done) values('w1',now(),0)")
    db.run("set role anon")
    assert db.run("select count(*) as n from worker_heartbeats")[0]["n"] == 0  # RLS hides rows
    with pytest.raises(Exception, match="row-level security"):
        db.run("insert into worker_heartbeats(worker_id,last_seen,jobs_done) values('w2',now(),0)")


def test_upgrade_from_production_keeps_users_cases_sessions_and_audit_history(empty, tmp_path):
    apply(empty, PRODUCTION)
    db = PgDatabase(empty.get_uri())
    # data written the way the production schema holds it
    db.run(
        "insert into users(id,email,password_hash,full_name,role,organization,phone,is_active,"
        "created_at) values('u1','old@example.com','x','Old Owner','owner','Old Org','',true,now())"
    )
    db.run(
        "insert into applications(id,owner_user_id,business_key,business_name,journey_type,status,"
        "created_at,updated_at) values('APP-old','u1','old-co','Old Co','light_loan_review',"
        "'in_review',now(),now())"
    )
    db.run(
        "insert into documents(id,application_id,owner_user_id,original_filename,storage_path,"
        "mime_type,size_bytes,sha256,created_at,stage) values('doc-old','APP-old','u1','a.pdf','p',"
        "'application/pdf',1,'h',now(),'saved')"
    )
    db.run(
        "insert into auth_sessions(id,user_id,family_id,token_hash,created_at,expires_at) "
        "values('s1','u1','f1','r',now(),now() + interval '1 day')"
    )
    log = AuditLog(db)
    log.append("u1", "owner", "application.create", "APP-old", {"journey": "light_loan_review"})
    before = {
        t: db.run(f"select * from {t} order by 1")
        for t in ("users", "applications", "auth_sessions", "audit_log")
    }

    apply(empty, [n for n in every() if n not in PRODUCTION])

    for table, old in before.items():
        new = db.run(f"select * from {table} order by 1")
        assert [{k: r[k] for k in o} for r, o in zip(new, old, strict=True)] == old, table
    doc = db.run("select * from documents where id='doc-old'")[0]
    assert doc["superseded_at"] is None and doc["replaces_document_id"] is None
    assert AuditLog(db).verify()["ok"] is True
    c = app_on(empty, tmp_path, "upgraded")
    r = c.get("/api/health")
    assert r.status_code == 200, r.text

    # rollback: the previous release keeps working on the upgraded schema (additive changes only)
    db.run(
        "insert into documents(id,application_id,owner_user_id,original_filename,storage_path,"
        "mime_type,size_bytes,sha256,created_at,stage) values('doc-rb','APP-old','u1','b.pdf','p2',"
        "'application/pdf',1,'h2',now(),'saved')"
    )


def test_whole_workflow_runs_on_postgres(empty, tmp_path):
    apply(empty, every())
    c = app_on(
        empty,
        tmp_path,
        "flow",
        ai_pipeline=True,
        demo_mode=True,
        agentic_supervisor=True,
        seed_demo=True,
        seed_demo_cases=False,
        seed_password=PW,
    )
    c.svc, c.queue = c.app.state.svc, c.app.state.svc.ai_queue
    owner = register(c, "client", "o@example.com")
    officer = register(c, "officer", "f@example.com", OFFICER_CODE)
    c.svc.db.run("update users set is_active=false where email='officer@kycbot.test'")
    aid = c.post(
        "/api/applications",
        headers=owner,
        json={"business_name": "Postgres Co", "journey_type": "full_onboarding"},
    ).json()["id"]
    for name, data in (
        ("gst.pdf", synth.digital_pdf([synth.GST_LINES])),
        ("pan.pdf", synth.digital_pdf([synth.PAN_LINES])),
        ("bank.pdf", b"%PDF-1.4 damaged"),
    ):
        r = c.post(
            f"/api/applications/{aid}/documents",
            headers=owner,
            files={"file": (name, data, "application/pdf")},
        )
        assert r.status_code == 200, r.text
    worker = make_worker(c)
    for _ in range(12):  # the supervisor schedules its next look; bring that moment forward
        worker.drain()
        if c.svc.row(aid)["assigned_officer_id"]:
            break
        c.svc.db.run("update supervisor_runs set next_tick_at=now() - interval '1 second'")
    assert c.svc.row(aid)["assigned_officer_id"], (
        [
            (a["action"], a["status"], a["error_code"])
            for a in c.svc.db.run("select * from agent_actions order by seq")
        ]
        + [dict(r)["status"] for r in c.svc.db.run("select * from supervisor_runs")]
        + [c.app.state.supervisor.inspect(aid)["phase"]]
    )
    ws = c.get(f"/api/officer/cases/{aid}/workspace", headers=officer)
    assert ws.status_code == 200, ws.text
    a = ws.json()["approval"]
    assert c.get(f"/api/owner/applications/{aid}/overview", headers=owner).status_code == 200
    assert (
        c.post(
            f"/api/officer/cases/{aid}/copilot",
            headers=officer,
            json={"message": "What is missing?"},
        ).status_code
        == 200
    )
    r = c.post(
        f"/api/officer/applications/{aid}/decision",
        headers=officer,
        json={
            "decision": "APPROVE",
            "reason": "Checked in person with the originals at the branch.",
            "evidence_version": a["evidence_version"],
            "acknowledged": [b["code"] for b in a["blockers"]],
        },
    )
    assert r.status_code == (200 if a["can_approve"] else 409), r.text
    assert AuditLog(PgDatabase(empty.get_uri())).verify()["ok"] is True


def test_a_case_from_before_the_reader_can_be_carried_on_after_the_release(
    empty, tmp_path, monkeypatch
):
    """Production holds open cases whose files the reader has never seen."""
    apply(empty, PRODUCTION)
    apply(empty, [n for n in every() if n not in PRODUCTION])
    old = app_on(empty, tmp_path, "carry", ai_pipeline=False, seed_demo=True, seed_password=PW)
    owner = register(old, "client", "old-owner@example.com")
    officer = register(old, "officer", "old-officer@example.com", OFFICER_CODE)
    aid = old.post(
        "/api/applications",
        headers=owner,
        json={"business_name": "Earlier Co", "journey_type": "full_onboarding"},
    ).json()["id"]
    pdf = synth.digital_pdf([synth.GST_LINES])
    files = {"file": ("gst.pdf", pdf, "application/pdf")}
    assert old.post(f"/api/applications/{aid}/documents", headers=owner, files=files).is_success
    db = old.app.state.svc.db
    uid = db.run("select id from users where email='old-officer@example.com'")[0]["id"]
    db.run(
        "update applications set status='in_review', assigned_officer_id=? where id=?", (uid, aid)
    )

    new = app_on(
        empty,
        tmp_path,
        "carry",
        ai_pipeline=True,
        demo_mode=True,
        agentic_supervisor=True,
        seed_demo=False,
    )
    new.svc, new.queue = new.app.state.svc, new.app.state.svc.ai_queue
    ws = new.get(f"/api/officer/cases/{aid}/workspace", headers=officer)
    assert ws.status_code == 200, ws.text
    assert not ws.json()["approval"]["can_approve"]  # unread files are never approvable
    db.run("update documents set stage='finished'")  # as the check before the reader left it
    said = new.get(f"/api/officer/cases/{aid}/workspace", headers=officer).json()["documents"]
    assert [d["check_outcome"]["label"] for d in said] == ["Not read by the document reader yet"]
    assert new.get(f"/api/owner/applications/{aid}/overview", headers=owner).is_success

    worker = make_worker(new)
    monkeypatch.setenv("FINAI_HOLD_CASES", f"APP-11111111,{aid}")  # blocked beats named
    monkeypatch.setenv("FINAI_ADOPT_CASES", aid)
    worker.drain()
    assert not new.svc.db.run("select 1 as x from supervisor_runs")
    monkeypatch.delenv("FINAI_HOLD_CASES")
    for name in ("", "APP-00000000", aid):  # only a case the owner has named is ever touched
        monkeypatch.setenv("FINAI_ADOPT_CASES", name)
        assert not new.svc.db.run("select 1 as x from supervisor_runs")
        for _ in range(8 if name == aid else 2):
            worker.drain()
            new.svc.db.run("update supervisor_runs set next_tick_at=now() - interval '1 second'")
    got = new.svc.db.run("select status from document_extractions where application_id=?", (aid,))
    assert [g["status"] for g in got] == ["ok"]
    after = new.get(f"/api/officer/cases/{aid}/workspace", headers=officer).json()["approval"]
    assert not [b for b in after["blockers"] if b["code"].startswith("unprocessed")]


def test_cases_assigned_before_the_release_show_only_to_their_own_officer(
    empty, tmp_path, monkeypatch
):
    """Three officers, two cases given to the third by the manager, one case nobody has."""
    apply(empty, PRODUCTION)
    apply(empty, [n for n in every() if n not in PRODUCTION])
    old = app_on(empty, tmp_path, "inbox", ai_pipeline=False, seed_demo=True, seed_password=PW)
    owner = register(old, "client", "inbox-owner@example.com")
    who = {
        n: register(old, "officer", f"inbox-{n}@example.com", OFFICER_CODE)
        for n in ("first", "second", "third")
    }
    cases = []
    for name in ("Decided Before", "Plain", "Nobody Has It"):
        aid = old.post(
            "/api/applications",
            headers=owner,
            json={"business_name": f"{name} Co", "journey_type": "full_onboarding"},
        ).json()["id"]
        files = {"file": ("a.txt", b"SYNTHETIC TEST DOCUMENT", "text/plain")}
        assert old.post(f"/api/applications/{aid}/documents", headers=owner, files=files).is_success
        cases.append(aid)
    given, loose = cases[:2], cases[2]
    db = old.app.state.svc.db
    db.run("update applications set status='in_review'")
    db.run("update users set staff_level='auditor' where email='inbox-third@example.com'")
    for aid in given:
        db.run(
            "update applications set assigned_branch='B', assigned_officer_id="
            "(select id from users where email='inbox-third@example.com') where id=?",
            (aid,),
        )
    db.run(
        "insert into decisions(packet_id,seq,decision,reason,officer,recorded_at) "
        "values(?,1,'REQUEST_RESCAN','clearer copy','x',now())",
        (given[0],),
    )
    before = db.run("select id,status,assigned_officer_id from applications order by id")

    monkeypatch.setenv("FINAI_HOLD_CASES", loose)
    on = dict(ai_pipeline=True, demo_mode=True, agentic_supervisor=True, original_view=False)
    new = app_on(empty, tmp_path, "inbox", seed_demo=False, **on)

    def inbox(n):
        r = new.get("/api/officer/inbox", headers=who[n])
        assert r.status_code == 200, r.text
        return {c["application_id"] for c in r.json()["cases"]}

    assert inbox("third") == set(given)
    assert inbox("first") == inbox("second") == set()
    for n in who:
        for aid in cases:
            mine = n == "third" and aid in given
            r = new.get(f"/api/officer/cases/{aid}/workspace", headers=who[n])
            assert r.status_code == (200 if mine else 404), (n, aid)
            r = new.get(f"/api/applications/{aid}", headers=who[n])
            assert r.status_code == (200 if mine else 404), (n, aid)
    assert db.run("select id,status,assigned_officer_id from applications order by id") == before


def test_the_backup_restores_to_the_same_data_on_the_live_structure(empty, tmp_path):
    """The release's backup, on production's structure and before the new migrations."""
    apply(empty, PRODUCTION)
    old = app_on(empty, tmp_path, "bak", ai_pipeline=False)
    owner = register(old, "client", "backup-owner@example.com")
    aid = old.post(
        "/api/applications",
        headers=owner,
        json={"business_name": "Backup \t Zoë\nCo", "journey_type": "full_onboarding"},
    ).json()["id"]
    empty.psql(
        "create schema storage; create table storage.objects(name text, bucket_id text, metadata jsonb);"
        "insert into documents(id,application_id,owner_user_id,original_filename,storage_path,"
        "mime_type,size_bytes,sha256) select 'd1',id,owner_user_id,'one.pdf','x','application/pdf',5,"
        f"'{backup.sha(b'%PDF-')}' from applications;"
        "insert into storage.objects values ('u/a/one.pdf','pannadesk-documents','{\"size\": 5}'),"
        "('x','another-bucket','{\"size\": 1}');"
    )
    http = httpx.Client(
        transport=httpx.MockTransport(
            lambda r: httpx.Response(
                200, content=b"%PDF-" if r.url.path.endswith("one.pdf") else b""
            )
        )
    )
    copy, pw = tmp_path / "copy.enc", "a long test password"
    try:
        note = backup.take(copy, pw, empty.get_uri(), "https://x.example", "k", http)
        assert note["tables"]["applications"]["rows"] == 1 and len(note["files"]) == 1
        with pytest.raises(backup.Stop, match="not empty"):  # never over existing data
            backup.restore(copy, pw, empty.get_uri())
        # the release's steps lose nothing, and the copy still goes into the old structure
        apply(empty, [n for n in every() if n not in PRODUCTION])
        assert rows(empty, "select business_name from applications")[0]["business_name"]
        with pytest.raises(backup.Stop, match="same migrations"):
            backup.restore(copy, pw, empty.get_uri())
        proof = backup.prove(copy, pw)
        assert proof["tables"] == note["tables"] and proof["matching"] == 1
        backup.tell(proof, "PROVED")
        sealed = copy.read_bytes()
        assert b"backup-owner@example.com" not in sealed and aid.encode() not in sealed
        with pytest.raises(backup.Stop, match="Wrong password"):
            backup.prove(copy, "another password")
        copy.write_bytes(sealed[:-9] + bytes([sealed[-9] ^ 1]) + sealed[-8:])
        with pytest.raises(backup.Stop, match="damaged"):
            backup.prove(copy, pw)
        with pytest.raises(backup.Stop, match="exists"):
            backup.take(copy, pw, empty.get_uri())
    finally:
        empty.psql("drop schema storage cascade")


def test_the_backup_is_refused_in_git_and_shared_folders(tmp_path):
    for place, why in ((MIG / "x.enc", "Git"), (tmp_path / "OneDrive - Bank" / "x.enc", "shared")):
        with pytest.raises(backup.Stop, match=why):
            backup.take(place, "p", "postgresql://nobody")
