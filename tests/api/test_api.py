import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from finai.agent1.ocr_reader import OcrPage
from finai.api.app import create_app

ROOT = Path(__file__).parents[2] / "data/synthetic_packets"
C = {"X-Demo-Session": "CLIENT-DEMO-01"}
O = {"X-Demo-Session": "OFFICER-DEMO-01"}  # noqa: E741
INTERNAL = ("HARD_FAIL", "SOFT_FLAG", "F-0", "GSTIN_", "checksum", "SYNTF", "ledger", "redaction")


class FakeOcr:
    def read(self, path):
        return [OcrPage(["Firm: Acme"], 0.9)]


@pytest.fixture
def client(tmp_path):
    return TestClient(create_app(workspace=tmp_path, ocr=FakeOcr()))


def upload(client, name, headers=C, ack="true", **kw):
    files = [("files", (f.name, f.read_bytes())) for f in sorted((ROOT / name).iterdir())]
    return client.post(
        "/api/packets/upload",
        files=files,
        data={"demo_ack": ack, "eval_date": "2026-12-15"},
        headers=headers,
        **kw,
    )


def test_login(client):
    r = client.post("/api/auth/dev-login", json={"demo_id": "OFFICER-DEMO-01"})
    assert r.json()["role"] == "officer" and "DEMO ONLY" in r.json()["banner"]
    assert client.post("/api/auth/dev-login", json={"demo_id": "alice@bank.com"}).status_code == 401
    assert client.get("/api/officer/packets").status_code == 401


def test_client_view_is_clean_and_officer_view_is_full(client):
    r = upload(client, "packet_04_bad_gstin_checksum")
    assert r.status_code == 200
    pid = r.json()["packet_id"]
    cv = client.get(f"/api/client/packets/{pid}", headers=C)
    assert cv.json() == r.json() and cv.json()["status"] == "ACTION_NEEDED"
    assert set(cv.json()) == {"packet_id", "status", "tracker", "message", "actions", "banner"}
    for bad in INTERNAL:
        assert bad not in cv.text
    ov = client.get(f"/api/officer/packets/{pid}", headers=O).json()
    assert ov["overall"] == "HARD_FAIL" and ov["pii_log"]["counts"]["aadhaar"] == 0
    assert {f["rule_id"] for f in ov["ledger"]["findings"]} >= {"GSTIN_CHECKSUM"}
    assert ov["case_brief"]["officer_brief"] and ov["documents"]
    assert client.get("/api/officer/packets", headers=O).json()[0]["packet_id"] == pid


def test_roles_are_separated(client):
    pid = upload(client, "packet_01_clean").json()["packet_id"]
    assert client.get(f"/api/officer/packets/{pid}", headers=C).status_code == 403
    assert client.get("/api/officer/packets", headers=C).status_code == 403
    assert client.get(f"/api/client/packets/{pid}", headers=O).status_code == 403
    other = {"X-Demo-Session": "CLIENT-DEMO-02"}
    assert client.get(f"/api/client/packets/{pid}", headers=other).status_code == 404
    assert client.get("/api/client/packets/PKT-nope", headers=C).status_code == 404


def test_packet_06_client_gets_rescan_instruction_without_pii(client):
    pid = upload(client, "packet_06_pii_and_unreadable").json()["packet_id"]
    text = client.get(f"/api/client/packets/{pid}", headers=C).text
    assert "re-scan page 2" in text and "test.owner" not in text and "00001" not in text


def test_upload_guards(client, tmp_path):
    assert upload(client, "packet_01_clean", ack="false").status_code == 400
    f = lambda n, b: client.post(
        "/api/packets/upload", files=[("files", (n, b))], data={"demo_ack": "true"}, headers=C
    )  # noqa: E731
    assert f("a.exe", b"x").status_code == 400
    assert f("../a.txt", b"x").status_code == 400
    r = f("a.txt", b"PAN ABCDE1234F")
    assert r.status_code == 422 and "DEMO ONLY" in r.text
    assert f("a.json", json.dumps({"n": "1234 5678 9012"}).encode()).status_code == 422
    assert f("a.png", b"x").status_code == 200  # goes through the (fake) OCR backend


def test_decisions(client):
    bad = upload(client, "packet_03_expired_license").json()["packet_id"]
    good = upload(client, "packet_01_clean").json()["packet_id"]
    url = lambda p: f"/api/officer/packets/{p}/decision"  # noqa: E731
    r = client.post(url(bad), json={"decision": "APPROVE", "reason": "ok"}, headers=O)
    assert r.status_code == 409
    assert (
        client.post(url(good), json={"decision": "APPROVE", "reason": "  "}, headers=O).status_code
        == 422
    )
    assert (
        client.post(url(good), json={"decision": "MAYBE", "reason": "x"}, headers=O).status_code
        == 422
    )
    assert (
        client.post(url(good), json={"decision": "APPROVE", "reason": "ok"}, headers=C).status_code
        == 403
    )
    assert (
        client.post(
            url(bad), json={"decision": "ESCALATE_HARD_FAIL", "reason": "expired"}, headers=O
        ).status_code
        == 200
    )
    assert (
        client.post(
            url(good), json={"decision": "APPROVE", "reason": "fine"}, headers=O
        ).status_code
        == 200
    )
    assert client.get(f"/api/client/packets/{good}", headers=C).json()["status"] == "APPROVED"
    log = client.get(f"/api/officer/packets/{bad}", headers=O).json()["decisions"]
    assert [d["decision"] for d in log] == ["ESCALATE_HARD_FAIL"]


def test_home_page_starts_at_login(client):
    r = client.get("/")
    assert r.status_code == 200 and 'id="login"' in r.text
    assert 'id="client" class="hide"' in r.text and 'id="officer" class="hide"' in r.text
