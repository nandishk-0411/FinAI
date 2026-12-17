import json
from pathlib import Path

import pytest
from apihelp import make_settings, with_users
from fastapi.testclient import TestClient

from finai.agent1.ocr_reader import OcrPage
from finai.api.app import create_app

ROOT = Path(__file__).parents[2] / "data/synthetic_packets"
INTERNAL = ("HARD_FAIL", "SOFT_FLAG", "F-0", "GSTIN_", "checksum", "SYNTF", "ledger", "redaction")


class FakeOcr:
    def read(self, path):
        return [OcrPage(["Firm: Acme"], 0.9)]


@pytest.fixture
def client(tmp_path):
    app = create_app(settings=make_settings(tmp_path), workspace=tmp_path, ocr=FakeOcr())
    return with_users(TestClient(app))


def upload(client, name, headers=None, ack="true", **kw):
    files = [("files", (f.name, f.read_bytes())) for f in sorted((ROOT / name).iterdir())]
    return client.post(
        "/api/client/packets",
        files=files,
        data={"demo_ack": ack, "eval_date": "2026-12-15"},
        headers=headers or client.C,
        **kw,
    )


def test_client_view_is_clean_and_officer_view_is_full(client):
    r = upload(client, "packet_04_bad_gstin_checksum")
    assert r.status_code == 200
    pid = r.json()["packet_id"]
    cv = client.get(f"/api/client/packets/{pid}", headers=client.C)
    assert cv.json() == r.json() and cv.json()["status"] == "ACTION_NEEDED"
    assert set(cv.json()) == {
        "packet_id",
        "status",
        "tracker",
        "message",
        "actions",
        "banner",
        "created_at",
        "files",
    }
    for bad in INTERNAL:
        assert bad not in cv.text
    ov = client.get(f"/api/officer/packets/{pid}", headers=client.O).json()
    assert ov["overall"] == "HARD_FAIL" and ov["pii_log"]["counts"]["aadhaar"] == 0
    assert {f["rule_id"] for f in ov["ledger"]["findings"]} >= {"GSTIN_CHECKSUM"}
    assert ov["case_brief"]["officer_brief"] and ov["documents"]
    assert client.get("/api/officer/packets", headers=client.O).json()[0]["packet_id"] == pid


def test_roles_are_separated(client):
    pid = upload(client, "packet_01_clean").json()["packet_id"]
    assert client.get(f"/api/officer/packets/{pid}", headers=client.C).status_code == 403
    assert client.get("/api/officer/packets", headers=client.C).status_code == 403
    assert client.get(f"/api/client/packets/{pid}", headers=client.O).status_code == 403
    assert client.get(f"/api/client/packets/{pid}", headers=client.C2).status_code == 404
    assert client.get("/api/officer/packets").status_code == 401
    assert client.get("/api/client/packets/PKT-nope", headers=client.C).status_code == 404


def test_packet_06_client_gets_rescan_instruction_without_pii(client):
    pid = upload(client, "packet_06_pii_and_unreadable").json()["packet_id"]
    text = client.get(f"/api/client/packets/{pid}", headers=client.C).text
    assert "re-scan page 2" in text and "test.owner" not in text and "00001" not in text


def test_upload_guards(client, tmp_path):
    assert upload(client, "packet_01_clean", ack="false").status_code == 400
    f = lambda n, b: client.post(
        "/api/client/packets",
        files=[("files", (n, b))],
        data={"demo_ack": "true"},
        headers=client.C,
    )  # noqa: E731
    assert f("a.exe", b"x").status_code == 400
    assert f("../a.txt", b"x").status_code == 200  # path stripped, stored as a.txt
    r = f("a.txt", b"PAN ABCDE1234F")
    assert r.status_code == 422 and "DEMO ONLY" in r.text
    assert f("a.json", json.dumps({"n": "1234 5678 9012"}).encode()).status_code == 422
    assert f("a.png", b"x").status_code == 200  # goes through the (fake) OCR backend


def test_decisions(client):
    bad = upload(client, "packet_03_expired_license").json()["packet_id"]
    good = upload(client, "packet_01_clean").json()["packet_id"]
    url = lambda p: f"/api/officer/packets/{p}/decision"  # noqa: E731
    r = client.post(
        url(bad), json={"decision": "APPROVE", "reason": "Reviewed evidence, ok"}, headers=client.O
    )
    assert r.status_code == 409
    assert (
        client.post(
            url(good), json={"decision": "APPROVE", "reason": "  "}, headers=client.O
        ).status_code
        == 422
    )
    assert (  # shorter than the 10-character maker-checker minimum
        client.post(
            url(good), json={"decision": "APPROVE", "reason": "too short"}, headers=client.O
        ).status_code
        == 422
    )
    assert (
        client.post(
            url(good), json={"decision": "MAYBE", "reason": "x"}, headers=client.O
        ).status_code
        == 422
    )
    assert (
        client.post(
            url(good),
            json={"decision": "APPROVE", "reason": "Reviewed evidence, ok"},
            headers=client.C,
        ).status_code
        == 403
    )
    assert (
        client.post(
            url(bad),
            json={"decision": "ESCALATE_HARD_FAIL", "reason": "Licence expired on file"},
            headers=client.O,
        ).status_code
        == 200
    )
    assert (
        client.post(
            url(good),
            json={"decision": "APPROVE", "reason": "Reviewed evidence, fine"},
            headers=client.O,
        ).status_code
        == 200
    )
    assert (
        client.get(f"/api/client/packets/{good}", headers=client.C).json()["status"] == "APPROVED"
    )
    log = client.get(f"/api/officer/packets/{bad}", headers=client.O).json()["decisions"]
    assert [d["decision"] for d in log] == ["ESCALATE_HARD_FAIL"]
