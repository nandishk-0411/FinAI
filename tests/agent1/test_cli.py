import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from finai.agent1.cli import main
from finai.agent1.llm import ExtractionResponse, FakeLLMClient, RawField, Scope, Segment
from finai.agent1.synthetic import synthetic_client

ROOT = Path(__file__).parents[2] / "data/synthetic_packets"
P06 = ROOT / "packet_06_pii_and_unreadable"
PACKETS = sorted(p.name for p in ROOT.iterdir())


def run(folder, out, capsys, **kw):
    code = main([str(folder), "--out", str(out)], **kw)
    return code, capsys.readouterr().out, out / "sanitized_packet.json"


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def test_packet_01_complete_all_found_no_hits(tmp_path, capsys):
    code, line, path = run(ROOT / "packet_01_clean", tmp_path, capsys)
    d = load(path)
    assert code == 0 and line.split() == ["packet_01_clean", "COMPLETE", str(path)]
    assert d["redaction_log"]["hits"] == [] and d["skipped_files"] == []
    assert len(d["documents"]) == 6
    assert all(f["status"] == "FOUND" for doc in d["documents"] for f in doc["fields"].values())


def test_packet_06_needs_attention_and_no_leaks(tmp_path, capsys):
    made = []

    def factory(ing):
        made.append(synthetic_client(ing))
        return made[0]

    code, line, path = run(P06, tmp_path, capsys, make_client=factory)
    d = load(path)
    assert code == 1 and line.split()[1] == "NEEDS_ATTENTION"
    log = d["redaction_log"]
    assert (log["counts"]["phone"], log["counts"]["email"], log["pre_masked"]) == (1, 1, 2)
    bill = next(x for x in d["documents"] if x["type"] == "UTILITY_BILL")
    assert [(p["page"], p["status"]) for p in bill["pages"]] == [
        (1, "OK"),
        (2, "UNREADABLE_NEEDS_RESCAN"),
    ]
    blob = path.read_text(encoding="utf-8") + line + "".join(r.prompt() for r in made[0].calls)
    for raw in ("00001", "test.owner", "example.com"):
        assert raw not in blob
    assert "lines" not in blob and "[REDACTED" not in path.read_text(encoding="utf-8")


@pytest.mark.parametrize("name", [p for p in PACKETS if p[7:9] in ("02", "03", "04", "05")])
def test_packets_02_to_05_run_through_complete(name, tmp_path, capsys):
    code, _, path = run(ROOT / name, tmp_path, capsys)
    assert code == 0
    types = {d["type"] for d in load(path)["documents"]}
    assert ("GST_CERTIFICATE" in types) == (name != "packet_05_name_conflict_missing_doc")


def test_planted_aadhaar_the_redactor_misses(tmp_path, capsys):
    pk = tmp_path / "pk"
    shutil.copytree(ROOT / "packet_01_clean", pk)
    f = pk / "pan_extract.json"
    f.write_text(f.read_text().replace('"status"', '"note": "1234 5678 9012", "status"'))
    code, _, path = run(pk, tmp_path / "o", capsys, detector=lambda line, keep: [])
    d = load(path)
    bad = [x for x in d["documents"] if x["status"] == "REDACTION_FAILED"]
    assert code == 1 and [(x["type"], x["source_file"], x["fields"]) for x in bad] == [
        ("UNKNOWN", "pan_extract.json", {})
    ]
    assert "1234 5678 9012" not in path.read_text()


def test_bad_usage_exits_2(tmp_path, capsys):
    assert main([str(tmp_path / "nope"), "--out", str(tmp_path / "o")]) == 2
    assert main([str(tmp_path), "--out", str(tmp_path / "o")]) == 2  # empty folder
    (tmp_path / "x.png").write_bytes(b"x")
    assert main([str(tmp_path), "--out", str(tmp_path / "o")]) == 2  # nothing supported
    assert main([str(ROOT / "packet_01_clean"), "--out", "data/anything"]) == 2
    with pytest.raises(SystemExit) as e:
        main([])
    assert e.value.code == 2
    assert not (tmp_path / "o").exists()


def test_unsupported_file_makes_packet_needs_attention(tmp_path, capsys):
    pk = tmp_path / "pk"
    shutil.copytree(ROOT / "packet_01_clean", pk)
    (pk / "scan.png").write_bytes(b"x")
    code, _, path = run(pk, tmp_path / "o", capsys)
    assert code == 1
    assert load(path)["skipped_files"] == [
        {"source_file": "scan.png", "reason": "UNSUPPORTED_EXTENSION"}
    ]


def test_schema_failure_exits_3_and_writes_nothing(tmp_path, capsys):
    def bad_client(ing):
        seg = Segment("PAN", Scope(), {"pan": RawField("x", 0, line=1)})  # page 0 is invalid
        return FakeLLMClient({s: ExtractionResponse([seg], {1: 1.0}) for s in ing.files})

    code, out, path = run(ROOT / "packet_01_clean", tmp_path / "o", capsys, make_client=bad_client)
    assert code == 3 and out == "" and not path.exists()


def test_two_runs_are_byte_identical(tmp_path, capsys):
    run(P06, tmp_path / "a", capsys)
    run(P06, tmp_path / "b", capsys)
    assert (tmp_path / "a/sanitized_packet.json").read_bytes() == (
        tmp_path / "b/sanitized_packet.json"
    ).read_bytes()


def test_module_entrypoint_and_default_out(tmp_path):
    r = subprocess.run(
        [sys.executable, "-m", "finai.agent1", str(ROOT / "packet_01_clean")],
        cwd=tmp_path,
        capture_output=True,
        text=True,
    )
    assert r.returncode == 0, r.stderr
    assert r.stdout.split()[:2] == ["packet_01_clean", "COMPLETE"]
    assert (tmp_path / "out/packet_01_clean/sanitized_packet.json").exists()
