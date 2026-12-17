import json
from datetime import date
from pathlib import Path

import pytest

from finai.agent1.cli import run_agent1
from finai.agent2.registry import MockRegistry
from finai.agent2.verify import verify
from finai.agent3.brief import SAFE_MESSAGE, build_brief
from finai.agent3.cli import main
from finai.agent3.llm import BriefDraft, DraftClaim, FakeBriefClient
from finai.agent3.models import CaseBrief
from finai.pipeline import main as pipeline_main

ROOT = Path(__file__).parents[2] / "data/synthetic_packets"
LEAKY = ("F-0", "HARD_FAIL", "SOFT_FLAG", "checksum", "mod-36", "fraud", "SYNTF", "registry")


def make(name, llm=None):
    pk = run_agent1(ROOT / name)
    led = verify(pk, date(2026, 12, 15), MockRegistry())
    return pk, led, build_brief(pk, led, llm)


def rules(b, kind=None):
    return {r.rule_id for r in b.reconciliation if kind in (None, r.details.get("kind"))}


@pytest.mark.parametrize("name", sorted(p.name for p in ROOT.iterdir()))
def test_all_packets_hard_lock_and_clean_client_text(name):
    pk, led, b = make(name)
    assert b.applicant_approved is False
    rank = ["PASS", "SOFT_FLAG", "UNVERIFIED_TIMEOUT", "MISSING_OR_UNVERIFIED", "HARD_FAIL"]
    assert rank.index(b.overall) >= rank.index(led.overall)
    assert b.hard_fail_ids == [f.id for f in led.findings if f.status == "HARD_FAIL"]
    assert b.flagged_claims == []
    ids = {f.id for f in led.findings} | {r.id for r in b.reconciliation}
    assert all(c in ids for cl in b.officer_brief for c in cl.refs)
    text = b.client_checklist.message + " ".join(i.text for i in b.client_checklist.items)
    for bad in LEAKY:
        assert bad not in text, bad


def test_reconciliation_findings():
    assert rules(make("packet_01_clean")[2], "MISMATCH") == set()
    assert "ADDRESS" in rules(make("packet_02_minor_typo")[2], "MINOR_DIFFERENCE")
    b5 = make("packet_05_name_conflict_missing_doc")[2]
    assert "NAME_TRADE" in rules(b5, "MISMATCH")
    assert any(
        "upload your GST registration certificate" in i.text for i in b5.client_checklist.items
    )
    b6 = make("packet_06_pii_and_unreadable")[2]
    assert any("re-scan page 2" in i.text for i in b6.client_checklist.items)


def test_hard_fail_stays_hard_fail_even_if_llm_says_approved():
    draft = BriefDraft([DraftClaim("The applicant is approved.", ["F-001"])], "Approved!", [])
    _, _, b = make("packet_03_expired_license", FakeBriefClient(draft))
    assert b.overall == "HARD_FAIL" and b.applicant_approved is False
    assert [f.reason for f in b.flagged_claims] == ["APPROVAL_LANGUAGE"]
    assert b.client_checklist.message == SAFE_MESSAGE
    with pytest.raises(ValueError):
        CaseBrief(**{**b.model_dump(), "overall": "PASS"})
    with pytest.raises(ValueError):
        CaseBrief(**{**b.model_dump(), "applicant_approved": True})


def test_citation_gate_drops_uncited_and_fake_citations():
    good = {"source_file": "pan_extract.json", "page": 1, "json_pointer": "/pan"}
    fake = {"source_file": "pan_extract.json", "page": 1, "json_pointer": "/nope"}
    draft = BriefDraft(
        [
            DraftClaim("ok id", ["F-001"]),
            DraftClaim("ok located", [good]),
            DraftClaim("no cite", []),
            DraftClaim("bad id", ["F-999"]),
            DraftClaim("bad located", [fake]),
            DraftClaim("mixed", ["F-001", "F-999"]),
        ],
        "Hello",
        [],
    )
    _, _, b = make("packet_01_clean", FakeBriefClient(draft))
    assert [c.text for c in b.officer_brief] == ["ok id", "ok located"]
    assert [f.reason for f in b.flagged_claims] == ["UNCITED"] + ["INVALID_CITATION"] * 3


def test_client_leaks_are_replaced_with_fixed_wording():
    leaks = [
        "Your GSTIN 29SYNTF0001R1ZI failed the mod-36 checksum, fraud. GSTIN_CHECKSUM",
        "Call 9876543210 (F-011)",
    ]
    ids = ["F-001"]
    draft = BriefDraft([], "Internal: HARD_FAIL", [DraftClaim(t, ids) for t in leaks])
    _, _, b = make("packet_04_bad_gstin_checksum", FakeBriefClient(draft))
    assert b.client_checklist.message == SAFE_MESSAGE
    assert {f.reason for f in b.flagged_claims} == {"CLIENT_TEXT_LEAK"}
    blob = json.dumps([i.text for i in b.client_checklist.items])
    for bad in ("fraud", "checksum", "9876543210", "SYNTF", "GSTIN_"):
        assert bad not in blob
    assert len(b.client_checklist.items) == 2


def test_cli_and_pipeline(tmp_path, capsys):
    out = tmp_path / "p"
    assert (
        pipeline_main(
            [
                str(ROOT / "packet_03_expired_license"),
                "--eval-date",
                "2026-12-15",
                "--out",
                str(out),
            ]
        )
        == 1
    )
    names = sorted(p.name for p in out.iterdir())
    assert names == ["case_brief.json", "sanitized_packet.json", "verification_ledger.json"]
    o2 = tmp_path / "q"
    args = [str(out / "sanitized_packet.json"), str(out / "verification_ledger.json")]
    assert main([*args, "--out", str(o2)]) == 1
    assert (o2 / "case_brief.json").read_bytes() == (out / "case_brief.json").read_bytes()
    assert main([str(tmp_path / "x"), args[1], "--out", "o"]) == 2
    (tmp_path / "bad.json").write_text("{}")
    assert main([str(tmp_path / "bad.json"), args[1], "--out", str(tmp_path / "z")]) == 3
    assert pipeline_main([str(tmp_path / "nope"), "--eval-date", "2026-12-15"]) == 2
    with pytest.raises(SystemExit) as e:
        pipeline_main([str(ROOT)])
    assert e.value.code == 2


def test_ledger_for_other_packet_rejected():
    pk, led, _ = make("packet_01_clean")
    other = run_agent1(ROOT / "packet_02_minor_typo")
    with pytest.raises(ValueError):
        build_brief(other, led)
