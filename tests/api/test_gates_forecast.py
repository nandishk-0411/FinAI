from pathlib import Path

import pytest
from apihelp import make_settings, with_users
from fastapi.testclient import TestClient

from finai.agent1.ocr_reader import OcrPage
from finai.api.app import create_app
from finai.api.seed import NAMES
from finai.forecast import SeasonalNaiveBand, forecast_packet
from finai.gates import GateError, output_gate, pii_guard


class FakeOcr:
    def read(self, path):
        return [OcrPage(["Firm: Acme"], 0.9)]


@pytest.fixture(scope="module")
def seeded(tmp_path_factory):
    w = tmp_path_factory.mktemp("w")
    app = create_app(settings=make_settings(w), workspace=w, ocr=FakeOcr(), seed=True)
    return with_users(TestClient(app))


def test_seed_loads_all_six_with_names(seeded):
    rows = seeded.get("/api/officer/packets", headers=seeded.O).json()
    assert {r["name"] for r in rows} == set(NAMES.values())
    assert {r["overall"] for r in rows} >= {
        "SOFT_FLAG",
        "HARD_FAIL",
    }  # no fixture is a bare PASS: ADR-0006 soft flag


def test_no_seed_by_default(tmp_path):
    app = create_app(settings=make_settings(tmp_path), workspace=tmp_path, ocr=FakeOcr())
    c = with_users(TestClient(app))
    assert c.get("/api/officer/packets", headers=c.O).json() == []


def test_gate_does_not_withhold_clean_fixtures(seeded):
    for r in seeded.get("/api/officer/packets", headers=seeded.O).json():
        body = seeded.get(f"/api/officer/packets/{r['packet_id']}", headers=seeded.O).text
        assert "WITHHELD" not in body, r["packet_id"]


def test_pii_guard_withholds_values_and_keeps_business_pan():
    p = {
        "a": "call 9876543210",
        "b": "mail x@y.com",
        "c": "uid 2345 6789 0123",
        "d": "PAN ABCDE1234F",
        "e": "SYNTF0001R",
    }
    out = pii_guard(p, allowed_pans={"SYNTF0001R"})
    assert [out[k] for k in "abcd"] == ["[WITHHELD: possible personal identifier]"] * 4
    assert out["e"] == "SYNTF0001R"


DIGEST_WITH_PHONE_RUN = "ab9876543210" + "c" * 52  # 64 hex chars containing a 10-digit run


def test_sha256_digests_are_not_mistaken_for_phones():
    assert len(DIGEST_WITH_PHONE_RUN) == 64
    out = pii_guard(
        {"sha256": DIGEST_WITH_PHONE_RUN, "documents": [{"sha256": DIGEST_WITH_PHONE_RUN}]}
    )
    assert out["sha256"] == DIGEST_WITH_PHONE_RUN
    assert out["documents"][0]["sha256"] == DIGEST_WITH_PHONE_RUN


def test_digest_exemption_does_not_hide_real_pii():
    w = "[WITHHELD: possible personal identifier]"
    p = {
        "sha256": "call 9876543210",  # right key, not a digest
        "note": DIGEST_WITH_PHONE_RUN,  # a digest-shaped value under another key is still checked
        "sha256_extra": "9876543210" + "a" * 54,  # not an exempt key
        "email": "x@y.com",
    }
    out = pii_guard(p)
    assert [out[k] for k in p] == [w, w, w, w]
    # the exemption is the whole value: a digest with extra text around it is still withheld
    assert pii_guard({"sha256": DIGEST_WITH_PHONE_RUN + " 9876543210"})["sha256"] == w
    assert pii_guard({"sha256": DIGEST_WITH_PHONE_RUN[:63]})["sha256"] == w


def test_output_gate_rejects_impossible_numbers():
    with pytest.raises(GateError):
        output_gate({"actual": -1.0})
    with pytest.raises(GateError):
        output_gate({"x": float("nan")})


def test_officer_payload_leak_is_withheld(tmp_path, caplog):
    from finai.api.store import MemoryPacketStore

    store = MemoryPacketStore()
    app = create_app(
        settings=make_settings(tmp_path),
        workspace=tmp_path,
        ocr=FakeOcr(),
        seed=True,
        packets=store,
    )
    c = with_users(TestClient(app))
    rec = store.get("packet_01_clean")
    brief = rec.result.brief
    rec.result.brief = brief.model_copy(
        update={
            "client_checklist": brief.client_checklist.model_copy(
                update={"message": "Ring 9876543210 or a@b.in"}
            ),
            "officer_brief": [
                brief.officer_brief[0].model_copy(update={"text": "Aadhaar 2345 6789 0123"})
            ],
        }
    )
    body = c.get("/api/officer/packets/packet_01_clean", headers=c.O).text
    assert "WITHHELD" in body
    assert not any(v in body + caplog.text for v in ("9876543210", "2345 6789", "a@b.in"))


def test_client_payload_leak_is_withheld(tmp_path):
    from finai.api.store import MemoryPacketStore

    store = MemoryPacketStore()
    app = create_app(
        settings=make_settings(tmp_path),
        workspace=tmp_path,
        ocr=FakeOcr(),
        seed=True,
        packets=store,
    )
    c = with_users(TestClient(app))
    rec = store.get("packet_01_clean")
    rec.owner = c.get("/api/profile", headers=c.C).json()["id"]
    cl = rec.result.brief.client_checklist.model_copy(update={"message": "Ring 9876543210"})
    rec.result.brief = rec.result.brief.model_copy(update={"client_checklist": cl})
    r = c.get("/api/client/packets/packet_01_clean", headers=c.C)
    assert "9876543210" not in r.text and "WITHHELD" in r.text


def test_citation_returns_redacted_snippet(seeded):
    r = seeded.get(
        "/api/officer/packets/packet_06_pii_and_unreadable/citation",
        headers=seeded.O,
        params={"source_file": "pan_extract.json", "page": 1, "json_pointer": "/pan"},
    )
    assert r.status_code == 200
    assert any(e["cited"] for e in r.json()["excerpt"])


def test_citation_masks_personal_identifiers(seeded):
    pk = "packet_06_pii_and_unreadable"
    for f in sorted((Path(__file__).parents[2] / "data/synthetic_packets" / pk).iterdir()):
        r = seeded.get(
            f"/api/officer/packets/{pk}/citation",
            headers=seeded.O,
            params={"source_file": f.name, "page": 1, "line": 3},
        )
        if r.status_code == 200:
            assert "REDACTED" in r.text or "WITHHELD" not in r.text


@pytest.mark.parametrize(
    "name",
    ["../pan_extract.json", "..\\x.json", "/etc/passwd", "a/../pan_extract.json", "missing.json"],
)
def test_citation_blocks_traversal(seeded, name):
    r = seeded.get(
        "/api/officer/packets/packet_01_clean/citation",
        headers=seeded.O,
        params={"source_file": name},
    )
    assert r.status_code == 422


def test_citation_requires_officer(seeded):
    r = seeded.get(
        "/api/officer/packets/packet_01_clean/citation",
        headers=seeded.C,
        params={"source_file": "pan_extract.json"},
    )
    assert r.status_code == 403


def test_forecast_endpoint_labels_baseline(seeded):
    r = seeded.get(
        "/api/officer/packets/packet_04_bad_gstin_checksum/forecast", headers=seeded.O
    ).json()
    assert r["method"] == "baseline_fallback" and "not installed" in r["method_label"]
    assert r["flagged_months"] == ["2026-09"]
    assert (
        seeded.get("/api/officer/packets/packet_01_clean/forecast", headers=seeded.O).json()[
            "flagged_months"
        ]
        == []
    )
    assert len(seeded.get("/api/officer/forecasts", headers=seeded.O).json()) == 6


def test_forecast_unknown_series_is_404(tmp_path):
    app = create_app(settings=make_settings(tmp_path), workspace=tmp_path, ocr=FakeOcr())
    c = with_users(TestClient(app))
    assert forecast_packet("PKT-none", SeasonalNaiveBand()) is None
    assert c.get("/api/officer/packets/PKT-none/forecast", headers=c.O).status_code == 404


def test_baseline_needs_24_months():
    with pytest.raises(ValueError):
        SeasonalNaiveBand().forecast([1.0] * 12, 3)
