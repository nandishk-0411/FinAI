"""Bad files, repeated and interrupted requests, and several chats at once."""

import time
from concurrent.futures import ThreadPoolExecutor

import pytest
from tests.agentic.conftest import make_worker, new_case
from tests.agentic.test_backend_gaps import (
    INV_BAD,
    INV_GOOD,
    case_with_invoice,
    decide,
    officer_of,
    pdf,
    replace,
)
from tests.ai.agentic import decision_body

URL = "/api/applications/{}/documents"
PDF = "application/pdf"


def send(c, aid, name, data, kind=PDF):
    return c.post(URL.format(aid), headers=c.owner, files={"file": (name, data, kind)})


@pytest.mark.parametrize(
    "name,data,kind",
    [
        ("empty.pdf", b"", PDF),
        ("program.exe", b"MZ" + b"0" * 100, "application/octet-stream"),
        ("renamed.pdf", b"MZ" + b"0" * 100, PDF),
        ("picture.pdf", b"\x89PNG\r\n\x1a\n" + b"0" * 100, PDF),
        ("big.pdf", b"%PDF-1.4" + b"0" * (11 * 1024 * 1024), PDF),
    ],
)
def test_a_bad_file_is_refused_with_a_reason_and_leaves_nothing(world, name, data, kind):
    aid = new_case(world)
    r = send(world, aid, name, data, kind)
    assert r.status_code in (400, 413, 415, 422), (r.status_code, r.text)
    assert r.json()["detail"]
    assert world.svc.documents(aid) == [] and world.queue.for_application(aid) == []


def test_a_damaged_file_does_not_stop_the_good_one(world):
    aid = new_case(world)
    assert send(world, aid, "broken.pdf", b"%PDF-1.4\nbroken").status_code == 200
    assert send(world, aid, "bill.pdf", pdf(INV_GOOD)).status_code == 200
    make_worker(world).drain()
    docs = world.get(f"/api/owner/applications/{aid}/overview", headers=world.owner).json()
    by = {d["filename"]: d for d in docs["documents_detail"]}
    assert "invoice" in str(by["bill.pdf"]).lower()
    assert any(o["document_id"] == by["broken.pdf"]["document_id"] for o in docs["outstanding"])


def test_an_upload_repeated_after_a_lost_answer_is_not_stored_twice(world):
    aid, data = new_case(world), pdf(INV_GOOD)
    with ThreadPoolExecutor(4) as pool:
        got = list(pool.map(lambda _: send(world, aid, "bill.pdf", data).status_code, range(4)))
    assert 200 in got and set(got) <= {200, 409}, got
    assert len(world.svc.documents(aid)) == 1
    make_worker(world).drain()
    n = world.svc.db.run("SELECT COUNT(*) AS n FROM document_extractions")[0]["n"]
    assert n == 1


def test_refreshing_while_files_are_read_shows_the_same_case(world):
    aid = new_case(world)
    for i in range(3):
        send(world, aid, f"b{i}.pdf", pdf([*INV_GOOD, f"Remarks: {i}"]))
    worker = make_worker(world)
    url = f"/api/owner/applications/{aid}/overview"
    steps = []
    for _ in range(3):
        view = world.get(url, headers=world.owner).json()
        assert len(view["documents_detail"]) == 3
        steps.append(view["progress_percent"] if "progress_percent" in view else 0)
        worker.run_once()
    worker.drain()
    assert steps == sorted(steps)
    assert len(world.get(url, headers=world.owner).json()["documents_detail"]) == 3


def test_six_chats_at_once_are_answered_in_their_own_case(world):
    cases = []
    for h in (world.owner, world.owner2):
        aid = new_case(world, h)
        r = world.post(URL.format(aid), headers=h, files={"file": ("b.pdf", pdf(INV_BAD), PDF)})
        assert r.status_code == 200
        cases.append((aid, h))
    make_worker(world).drain()

    def talk(i):
        aid, h = cases[i % 2]
        url = f"/api/owner/applications/{aid}/chat"
        return world.post(url, headers=h, json={"message": f"What is missing {i}?"})

    start = time.perf_counter()
    with ThreadPoolExecutor(6) as pool:
        answers = list(pool.map(talk, range(6)))
    assert [r.status_code for r in answers] == [200] * 6
    assert time.perf_counter() - start < 30
    for n, (aid, h) in enumerate(cases):
        talk_of = world.get(f"/api/owner/applications/{aid}/chat", headers=h).text
        for i in range(6):
            assert (f"missing {i}?" in talk_of) is (i % 2 == n)


def test_a_file_replaced_while_the_officer_decides_makes_the_decision_stale(world):
    aid, inv = case_with_invoice(world, INV_GOOD)
    h = officer_of(world, aid)
    body = decision_body(world, aid, h, "APPROVE", "Reviewed against the documents.")
    assert replace(world, aid, inv["id"], "new.pdf", pdf(INV_BAD)).status_code == 200
    url = f"/api/officer/applications/{aid}/decision"
    assert world.post(url, headers=h, json=body).status_code == 409  # still being read
    make_worker(world).drain()
    late = world.post(url, headers=h, json=body)
    assert late.status_code == 409, late.text
    assert decide(world, aid).status_code == 409  # the new bill is wrong
    assert world.svc.db.run("SELECT COUNT(*) AS n FROM decisions")[0]["n"] == 0
