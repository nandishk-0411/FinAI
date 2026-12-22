import pytest

from finai.api.seed import seed_synthetic
from finai.api.store import MemoryPacketStore
from finai.gates import GateError
from finai.mcp_server import READ_ONLY, KycbotTools, build_server


@pytest.fixture(scope="module")
def tools(tmp_path_factory):
    s = MemoryPacketStore()
    seed_synthetic(s, tmp_path_factory.mktemp("m"))
    return KycbotTools(s)


def test_list_and_summary(tools):
    assert len(tools.list_packets()) == 6
    s = tools.get_packet_summary("packet_03_expired_license")
    assert s["overall"] == "HARD_FAIL" and s["hard_fail_ids"]
    assert "WITHHELD" not in str(s)


@pytest.mark.parametrize("bad", ["", "../x", "a b", "x" * 65, None, 5, "packet_01_clean; drop"])
def test_invalid_packet_ids_rejected(tools, bad):
    with pytest.raises(GateError):
        tools.get_packet_summary(bad)


def test_unknown_packet(tools):
    with pytest.raises(GateError):
        tools.get_packet_summary("PKT-none")


def test_gstin_tool(tools):
    good = tools.verify_gstin_checksum("29SYNTF0001R1ZI")
    assert good["checksum_ok"] is True
    assert tools.verify_gstin_checksum("29SYNTF0001R1ZA")["checksum_ok"] is False
    for bad in ("short", "29synTF0001R1ZI", "29SYNTF0001R1Z!X", None):
        with pytest.raises(GateError):
            tools.verify_gstin_checksum(bad)


def test_registry_tool(tools):
    assert tools.lookup_mock_registry("SYNTF0001R")["found"] is True
    assert tools.lookup_mock_registry("SYNTF9999Z")["found"] is False
    with pytest.raises(GateError):
        tools.lookup_mock_registry("not-a-pan")


def test_forecast_tool_is_gone(tools):
    from finai.mcp_server import READ_ONLY

    assert not hasattr(tools, "get_forecast_summary")
    assert "get_forecast_summary" not in READ_ONLY


def test_decision_is_request_only(tools):
    r = tools.request_officer_decision(
        "packet_01_clean", "REQUEST_RESCAN", "Page 2 is blurry, rescan please."
    )
    assert r["status"] == "PENDING_HUMAN_REVIEW" and tools.requests[-1] is r
    assert tools.packets.get("packet_01_clean") is not None


@pytest.mark.parametrize("reason", ["", "short", "         x         ", None, "y" * 1001])
def test_short_or_bad_reason_rejected(tools, reason):
    with pytest.raises(GateError):
        tools.request_officer_decision("packet_01_clean", "REQUEST_RESCAN", reason)


def test_bypass_attempts(tools):
    with pytest.raises(GateError):
        tools.request_officer_decision("packet_01_clean", "AUTO_APPROVE", "valid long reason here")
    with pytest.raises(GateError):  # HARD_FAIL cannot be approved even as a request
        tools.request_officer_decision(
            "packet_03_expired_license", "APPROVE", "valid long reason here"
        )


def test_personal_data_in_reason_is_withheld(tools):
    r = tools.request_officer_decision(
        "packet_01_clean", "REQUEST_RESCAN", "Customer phone 9876543210 called"
    )
    assert "9876543210" not in str(r) and "WITHHELD" in r["reason"]


def test_server_registers_every_tool(tools):
    import asyncio

    names = {t.name for t in asyncio.run(build_server(tools).list_tools())}
    assert names == set(READ_ONLY) | {"request_officer_decision", "copilot_case_tool"}
