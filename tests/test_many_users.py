"""Many people at once on a real Postgres, with two copies of the application (as Vercel runs it)
and two workers. Measures nothing about speed; it checks that nothing is lost, doubled or mixed."""

import threading
from concurrent.futures import ThreadPoolExecutor

import pytest
from tests.ai import synth
from tests.ai.agentic import decision_body
from tests.ai.conftest import make_worker
from tests.api.apihelp import OFFICER_CODE, PW
from tests.test_migrations_postgres import app_on, apply, every, register, server  # noqa: F401
from tests.test_migrations_postgres import empty as empty_db  # noqa: F401

from finai.ai import visits  # noqa: E402

pytest.importorskip("pgserver")
OWNERS, FILES = 8, 3


def files(i):
    bill = ["Tax Invoice", f"Invoice No: INV-{100 + i}", "Quantity: 10", "Rate: 100", "Total: 1000"]
    return {
        "gst.pdf": synth.digital_pdf([[*synth.GST_LINES, f"Remarks: {i}"]]),
        "pan.pdf": synth.digital_pdf([[*synth.PAN_LINES, f"Remarks: {i}"]]),
        "bill.pdf": synth.digital_pdf([bill]),
    }


def test_eight_owners_two_app_copies_two_workers(empty_db, tmp_path):  # noqa: F811
    apply(empty_db, every())
    over = dict(
        ai_pipeline=True,
        demo_mode=True,
        agentic_supervisor=True,
        seed_demo=True,
        seed_demo_cases=False,
        seed_password=PW,
    )
    copies = [app_on(empty_db, tmp_path, n, **over) for n in ("one", "two")]
    for c in copies:
        c.svc = c.app.state.svc
        c.queue = c.svc.ai_queue
    a, b = copies
    b.svc.storage = a.svc.storage  # one private file store, as in Supabase
    a.svc.db.run("update users set is_active=false where email='officer@kycbot.test'")
    officers = [register(a, "officer", f"f{n}@example.com", OFFICER_CODE) for n in range(2)]
    owners = [register(copies[n % 2], "client", f"o{n}@example.com") for n in range(OWNERS)]

    # every owner opens a case and sends three files at the same moment, through either copy
    start = threading.Barrier(OWNERS)

    def visit(n):
        c, h = copies[n % 2], owners[n]
        start.wait()
        r = c.post(
            "/api/applications",
            headers=h,
            json={"business_name": f"Shop {n}", "journey_type": "full_onboarding"},
        )
        aid = r.json()["id"]
        for name, data in files(n).items():
            other = copies[(n + 1) % 2]  # the next request may land on the other copy
            r = other.post(
                f"/api/applications/{aid}/documents",
                headers=h,
                files={"file": (name, data, "application/pdf")},
            )
            assert r.status_code == 200, r.text
        return aid

    with ThreadPoolExecutor(OWNERS) as pool:
        cases = list(pool.map(visit, range(OWNERS)))
    assert len(set(cases)) == OWNERS
    n = a.svc.db.run("select count(*) as n from documents")[0]["n"]
    assert n == OWNERS * FILES

    # two workers share the queue: each file is read once
    workers = [make_worker(c) for c in copies]
    with ThreadPoolExecutor(2) as pool:
        list(pool.map(lambda w: w.drain(), workers))
    for _ in range(12):
        if not a.svc.db.run(
            "select 1 as x from applications where assigned_officer_id is null limit 1"
        ):
            break
        a.svc.db.run("update supervisor_runs set next_tick_at=now() - interval '1 second'")
        workers[0].drain()
    reads = a.svc.db.run("select document_id, count(*) as n from document_extractions group by 1")
    assert len(reads) == OWNERS * FILES and all(r["n"] == 1 for r in reads)
    load = a.svc.db.run(
        "select assigned_officer_id as o, count(*) as n from applications group by 1"
    )
    assert sorted(r["n"] for r in load) == [OWNERS // 2, OWNERS // 2]  # shared out evenly

    # nobody sees another person's case
    for i, h in enumerate(owners):
        mine = b.get("/api/owner/applications", headers=h).json()
        assert [x["application_id"] for x in mine] == [cases[i]]
        other = cases[(i + 1) % OWNERS]
        assert a.get(f"/api/owner/applications/{other}/overview", headers=h).status_code == 404

    # the same decision arrives twice at the same moment, once on each copy
    ids = [
        c.get("/api/auth/profile", headers=h).json()["id"]
        for c, h in zip(copies, officers, strict=True)
    ]

    def officer(aid):
        return officers[ids.index(a.svc.row(aid)["assigned_officer_id"])]

    def twice(aid):
        h = officer(aid)
        body = decision_body(a, aid, h, "ESCALATE_HARD_FAIL", "Papers are missing for this shop.")
        url = f"/api/officer/applications/{aid}/decision"
        with ThreadPoolExecutor(2) as two:
            return [
                r.status_code for r in two.map(lambda c: c.post(url, headers=h, json=body), copies)
            ]

    for aid in cases[:4]:
        got = twice(aid)
        assert 200 in got and set(got) <= {200, 409}, got
    counts = a.svc.db.run("select packet_id, count(*) as n from decisions group by 1")
    assert sorted(r["packet_id"] for r in counts) == sorted(cases[:4])
    assert all(r["n"] == 1 for r in counts)
    kept = a.svc.db.run(
        "select application_id from case_memory_chunks where source_type='case_outcome'"
    )
    assert sorted(r["application_id"] for r in kept) == sorted(cases[:4])
    assert visits.earlier(b.svc, a.svc.row(cases[0])["business_key"], "another") != []

    # an officer's correction is stored and used on Postgres too
    aid = cases[5]
    h = officer(aid)
    read = a.get(f"/api/officer/applications/{aid}/ai", headers=h).json()["documents"]
    doc, f = next((d, f) for d in read for f in d["fields"] if f["name"] == "total")
    fix = {"document_id": doc["document_id"], "evidence_id": f["evidence_id"]}
    fix |= {"corrected_value": "999", "reason": "Compared with the paper copy."}
    url = f"/api/officer/applications/{aid}/ai/corrections"
    assert a.post(url, headers=h, json=fix).json()["duplicate"] is False
    assert b.post(url, headers=h, json=fix).json()["duplicate"] is True

    # a new copy starts with nothing in memory: people, cases, files and figures are all still there
    fresh = app_on(empty_db, tmp_path, "three", **over)
    login = fresh.post("/api/auth/login", json={"email": "o0@example.com", "password": PW})
    h = {"Authorization": f"Bearer {login.json()['token']}"}
    seen = fresh.get(f"/api/owner/applications/{cases[0]}/overview", headers=h).json()
    assert len(seen["documents_detail"]) == FILES and seen["stage"] == "Officer Review"
    notes = fresh.get("/api/notifications", headers=h).json()
    assert sum("decision" in str(x.get("kind", "")) for x in notes["notifications"]) == 1
    login = fresh.post("/api/auth/login", json={"email": "manager@kycbot.test", "password": PW})
    m = {"Authorization": f"Bearer {login.json()['token']}"}
    ops = fresh.get("/api/manager/ops/overview", headers=m).json()
    assert ops["cases"]["total"] == OWNERS and ops["cases"]["completed"] == 0
    # escalated cases are not finished: each one is on the manager's list
    assert sum(e["type"] == "case_escalated" for e in ops["exceptions"]) == 4
    assert ops["jobs"]["by_status"]["succeeded"] == OWNERS * FILES
    assert fresh.get("/api/manager/ops/audit", headers=m).json()["chain"]["ok"] is True
