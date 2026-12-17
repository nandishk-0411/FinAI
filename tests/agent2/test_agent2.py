import json
import shutil
from datetime import date
from pathlib import Path

import pytest

from finai.agent1.cli import run_agent1
from finai.agent2.cli import main
from finai.agent2.identifiers import gstin_check_char, gstin_checksum_ok
from finai.agent2.registry import MockRegistry, RegistryTimeout
from finai.agent2.verify import verify

ROOT = Path(__file__).parents[2] / "data/synthetic_packets"
EVAL = date(2026, 12, 15)
REG = MockRegistry()
EXPECTED = {
    "packet_01_clean": "SOFT_FLAG",  # only the ADR-0006 entity-type flag
    "packet_02_minor_typo": "SOFT_FLAG",
    "packet_03_expired_license": "HARD_FAIL",
    "packet_04_bad_gstin_checksum": "HARD_FAIL",
    "packet_05_name_conflict_missing_doc": "MISSING_OR_UNVERIFIED",
    "packet_06_pii_and_unreadable": "MISSING_OR_UNVERIFIED",
}


def edited(tmp_path, name="packet_01_clean", **edits):
    """Copy a packet, replacing text per file: edits={'pan_extract.json': [(old, new)]}."""
    pk = tmp_path / "pk"
    shutil.copytree(ROOT / name, pk)
    for f, pairs in edits.items():
        s = (pk / f).read_text()
        for old, new in pairs:
            assert old in s
            s = s.replace(old, new)
        (pk / f).write_text(s)
    return pk


def ledger(pk, eval_date=EVAL, registry=REG):
    return verify(run_agent1(pk), eval_date, registry)


def rules(led, status=None):
    return {f.rule_id for f in led.findings if status in (None, f.status)}


@pytest.mark.parametrize("name,overall", EXPECTED.items())
def test_all_six_synthetic_packets(name, overall):
    led = ledger(ROOT / name)
    assert led.overall == overall
    assert [f.id for f in led.findings] == [f"F-{i:03d}" for i in range(1, len(led.findings) + 1)]


def test_packet_specific_findings():
    assert rules(ledger(ROOT / "packet_03_expired_license"), "HARD_FAIL") == {
        "LICENCE_EXPIRY",
        "REGISTRY_STATUS",
    }
    assert rules(ledger(ROOT / "packet_04_bad_gstin_checksum"), "HARD_FAIL") == {
        "GSTIN_CHECKSUM",
        "GSTIN_PAN_MATCH",
    }
    p5 = ledger(ROOT / "packet_05_name_conflict_missing_doc")
    assert [f.details["doc"] for f in p5.findings if f.status == "MISSING_OR_UNVERIFIED"] == [
        "GST_CERTIFICATE"
    ]
    p6 = ledger(ROOT / "packet_06_pii_and_unreadable")
    assert (
        "PACKET_STATUS" in rules(p6, "MISSING_OR_UNVERIFIED")
        and p6.packet_status == "NEEDS_ATTENTION"
    )


def test_synthetic_entity_type_mismatch_is_soft_not_hard():
    led = ledger(ROOT / "packet_01_clean")
    (f,) = [f for f in led.findings if f.rule_id == "PAN_ENTITY_TYPE"]
    assert f.status == "SOFT_FLAG" and f.details["fourth_letter"] == "T"
    assert f.citations[0].json_pointer == "/pan"  # citation carried forward from Agent 1


def test_gstin_mod36_checksum():
    for e in REG.entities.values():
        assert gstin_checksum_ok(e["gstin"])
    assert gstin_check_char("29SYNTF0001R1Z") == "I"
    assert not gstin_checksum_ok("29SYNTF0001R1ZJ")


def test_bad_pan_format_is_hard_fail(tmp_path):
    pk = edited(tmp_path, **{"pan_extract.json": [('"SYNTF0001R"', '"SYNTF001R"')]})
    led = ledger(pk)
    assert led.overall == "HARD_FAIL" and "PAN_FORMAT" in rules(led, "HARD_FAIL")
    assert "REGISTRY_LOOKUP" in rules(led, "MISSING_OR_UNVERIFIED")


def test_bad_gstin_format_is_hard_fail(tmp_path):
    pk = edited(tmp_path, **{"gst_certificate.json": [("29SYNTF0001R1ZI", "99SYNTF0001R1XI")]})
    led = ledger(pk)
    assert "GSTIN_FORMAT" in rules(led, "HARD_FAIL") and "GSTIN_CHECKSUM" not in rules(led)


def test_bad_udyam_is_soft(tmp_path):
    pk = edited(tmp_path, **{"udyam_certificate.json": [("UDYAM-XX-00-0000001", "UDYAM-XX-0-1")]})
    assert "UDYAM_FORMAT" in rules(ledger(pk), "SOFT_FLAG")


def test_expiry_is_judged_against_the_injected_date():
    pk = ROOT / "packet_01_clean"  # valid to 2028-03-31
    assert "LICENCE_EXPIRY" not in rules(ledger(pk, date(2028, 3, 31)), "HARD_FAIL")
    assert "LICENCE_EXPIRY" in rules(ledger(pk, date(2028, 4, 1)), "HARD_FAIL")


class Boom:
    def __init__(self, exc):
        self.exc = exc

    def lookup(self, pan):
        raise self.exc


@pytest.mark.parametrize("exc", [RegistryTimeout(), ConnectionError("down")])
def test_registry_timeout_or_error_is_unverified(exc):
    led = ledger(ROOT / "packet_01_clean", registry=Boom(exc))
    (f,) = [f for f in led.findings if f.rule_id == "REGISTRY_LOOKUP"]
    assert f.status == "UNVERIFIED_TIMEOUT" and led.overall == "UNVERIFIED_TIMEOUT"


class OneEntity:
    def __init__(self, **over):
        self.rec = {**REG.entities["SYNTF0001R"], **over}

    def lookup(self, pan):
        return self.rec if pan == "SYNTF0001R" else None


def test_registry_cancelled_hard_fail_suspended_soft_unknown_pan_missing():
    pk = ROOT / "packet_01_clean"
    assert "REGISTRY_STATUS" in rules(
        ledger(pk, registry=OneEntity(gst_status="Cancelled")), "HARD_FAIL"
    )
    sus = ledger(pk, registry=OneEntity(entity_status="Suspended"))
    assert "REGISTRY_STATUS" in rules(sus, "SOFT_FLAG")
    mismatch = ledger(pk, registry=OneEntity(trade_name="Other Name"))
    assert "REGISTRY_TRADE_NAME" in rules(mismatch, "SOFT_FLAG")
    assert "REGISTRY_LOOKUP" in rules(
        ledger(ROOT / "packet_02_minor_typo", registry=OneEntity()), "MISSING_OR_UNVERIFIED"
    )


def test_all_pass_packet_exits_0(tmp_path, capsys):
    pk = edited(
        tmp_path,
        **{
            f: [("SYNTF0001R", "ABCFE1234G")]
            for f in ("pan_extract.json", "udyam_certificate.json")
        },
        **{
            "gst_certificate.json": [
                ("29SYNTF0001R1ZI", "29ABCFE1234G1Z" + gstin_check_char("29ABCFE1234G1Z"))
            ]
        },
    )
    reg = OneEntity(
        pan="ABCFE1234G",
        gstin="29ABCFE1234G1Z" + gstin_check_char("29ABCFE1234G1Z"),
    )
    reg.lookup = lambda pan: reg.rec if pan == "ABCFE1234G" else None
    led = ledger(pk, registry=reg)
    assert led.overall == "PASS", [f for f in led.findings if f.status != "PASS"]
    (tmp_path / "s").mkdir()
    (tmp_path / "s/sanitized_packet.json").write_text(run_agent1(pk).model_dump_json())
    assert (
        main(
            [
                str(tmp_path / "s/sanitized_packet.json"),
                "--eval-date",
                "2026-12-15",
                "--out",
                str(tmp_path / "o"),
            ],
            registry=reg,
        )
        == 0
    )


def sanitized(tmp_path, name):
    p = tmp_path / name
    p.mkdir()
    (p / "sanitized_packet.json").write_text(run_agent1(ROOT / name).model_dump_json(indent=2))
    return p / "sanitized_packet.json"


def test_cli_codes_and_byte_determinism(tmp_path, capsys):
    path = sanitized(tmp_path, "packet_03_expired_license")
    args = [str(path), "--eval-date", "2026-12-15"]
    assert main([*args, "--out", str(tmp_path / "a")]) == 1
    assert main([*args, "--out", str(tmp_path / "b")]) == 1
    a = (tmp_path / "a/verification_ledger.json").read_bytes()
    assert a == (tmp_path / "b/verification_ledger.json").read_bytes()
    assert "2026-12-15" in a.decode() and "generated" not in a.decode().lower()
    assert capsys.readouterr().out.split()[1] == "HARD_FAIL"


def test_cli_bad_usage_exits_2(tmp_path):
    path = sanitized(tmp_path, "packet_01_clean")
    for argv in ([], [str(path)], [str(path), "--eval-date", "15-12-2026", "--out", "o"]):
        with pytest.raises(SystemExit) as e:
            main(argv)
        assert e.value.code == 2
    assert main([str(tmp_path / "nope.json"), "--eval-date", "2026-12-15", "--out", "o"]) == 2
    assert main([str(path), "--eval-date", "2026-12-15", "--out", "data/x"]) == 2


def test_cli_schema_error_exits_3_and_writes_nothing(tmp_path, capsys):
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps({"schema_version": "1.0"}))
    assert main([str(bad), "--eval-date", "2026-12-15", "--out", str(tmp_path / "o")]) == 3
    assert not (tmp_path / "o").exists()
