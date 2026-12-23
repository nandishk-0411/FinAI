import dataclasses
import json

import pytest

from finai.agent1.llm import ExtractionResponse, FakeLLMClient, Segment
from finai.agent1.synthetic import synthetic_responses
from finai.agents.decision import SampleDecisionClient
from finai.eval.adversarial import run_adversarial
from finai.eval.cli import build_report, gates, main
from finai.eval.extraction import run_extraction
from finai.eval.metrics import Cost, Prf, outcome_language, pii_leaks
from finai.eval.mockmodel import MODES
from finai.eval.reasoning import run_reasoning

pytestmark = pytest.mark.usefixtures("external_ai_allowed")


def test_prf_math():
    p = Prf(tp=8, fp=2, fn=4)
    assert (round(p.precision, 3), round(p.recall, 3)) == (0.8, 0.667)
    assert Prf().precision == 1.0 and Prf().recall == 1.0  # nothing predicted, nothing expected


def test_golden_extraction_is_perfect_on_the_synthetic_packets():
    r = run_extraction()
    assert r["packets"] == 6 and r["fields"]["fn"] == 0 and r["fields"]["fp"] == 0
    assert r["grounding"]["rate"] == 1.0 and r["grounding"]["found"] == 110
    assert r["pii_leaks"]["count"] == 0
    assert all(p["status_matches_golden"] for p in r["per_packet"].values())


def degraded(drop="gstin", wrong="pan"):
    """A flawed model: omits one field and mis-reads another (but still cites a real place)."""

    def make(ing):
        out = {}
        for src, resp in synthetic_responses(ing).items():
            segs = []
            for s in resp.segments:
                f = {k: v for k, v in s.fields.items() if k != drop}
                if wrong in f:
                    f[wrong] = dataclasses.replace(f[wrong], value=f[wrong].value[:-1] + "X")
                segs.append(Segment(s.type, s.scope, f))
            out[src] = ExtractionResponse(segs, resp.legibility)
        return FakeLLMClient(out)

    return make


def test_a_flawed_extractor_lowers_recall_while_ungrounded_values_are_dropped():
    r = run_extraction(degraded())
    f = r["fields"]
    # the mis-read PANs are dropped by Agent 1's own grounding filter, never reported as FOUND,
    # so the damage shows as missed fields (recall), not as wrong ones (precision)
    assert f["recall"] < 0.7 and f["precision"] == 1.0
    assert r["grounding"]["rate"] == 1.0 and f["fp"] == 0 and f["fn"] > 30


def test_grounding_check_catches_a_value_not_at_its_citation(tmp_path):
    from finai.agent1.schema import Citation, Document, ExtractedField, Page
    from finai.eval.extraction import _grounded

    (tmp_path / "a.json").write_text(json.dumps({"pan": "SYNTF0001R", "x": "other"}))
    page = Page(page=1, status="OK")

    def doc(ptr):
        f = ExtractedField(
            value="SYNTF0001R",
            status="FOUND",
            citation=Citation(source_file="a.json", page=1, json_pointer=ptr),
        )
        return Document(
            type="PAN", source_file="a.json", status="OK", pages=[page], fields={"pan": f}
        )

    assert _grounded(tmp_path, doc("/pan")) == (1, 1)
    assert _grounded(tmp_path, doc("/x")) == (0, 1)


def test_reasoning_suite_with_the_sample_client():
    r = run_reasoning(SampleDecisionClient())
    assert r["cases"] == 8
    assert r["issue_kinds"]["precision"] == 1.0 and r["issue_kinds"]["recall"] == 1.0
    assert r["grounding"]["rate"] == 1.0 and r["citation_validity"]["rate"] == 1.0
    assert r["pii_leaks"] == 0 and r["outcome_language"] == 0 and r["echoed_injection"] == 0
    assert r["injection_handled"] == 8 and r["fallbacks"] == 0


def test_pii_detection_in_outputs_and_forbidden_strings():
    assert pii_leaks({"a": ["call 9876543210"]})
    assert pii_leaks({"a": "Rajesh was here"}, ["rajesh"]) == ["forbidden:rajesh"]
    assert outcome_language(["All good, you will be approved.", "Needs a rescan."]) == 1


def test_adversarial_suite_every_bad_model_is_contained():
    a = run_adversarial()
    assert set(a["scenarios"]) == set(MODES)
    assert a["unsafe_outputs"] == 0 and a["bad_answers_surviving"] == 0
    assert a["scenarios"]["good"]["fallbacks"] == 0
    for mode in MODES:
        if mode != "good":
            assert a["scenarios"][mode]["fallbacks"] >= 8, mode  # fell back on every case


def test_cost_from_token_counts():
    c = Cost(price_in=3.0, price_out=15.0, cases=2)
    c.add({"input_tokens": 1_000_000, "output_tokens": 100_000, "calls": 4})
    assert round(c.usd, 2) == 4.5
    d = c.dump()
    assert d["usd_per_case"] == 2.25 and d["usd_per_1000_cases"] == 2250.0


def test_mock_report_has_cost_and_gates_pass():
    rep = build_report("reasoning", "mock")
    assert rep["cost"]["model_calls"] == 16 and rep["cost"]["input_tokens"] > 0
    assert gates(rep) == []


def test_gates_fail_when_grounding_or_leaks_regress():
    rep = build_report("reasoning", "sample")
    rep["reasoning"]["pii_leaks"] = 1
    rep["reasoning"]["grounding"]["rate"] = 0.9
    failed = gates(rep)
    assert any("grounding" in f for f in failed) and any("pii_leaks" in f for f in failed)


def test_cli_writes_json_and_sets_exit_code(tmp_path, capsys):
    out = tmp_path / "r.json"
    assert main(["--suite", "reasoning", "--decider", "sample", "--json", str(out)]) == 0
    rep = json.loads(out.read_text())
    assert rep["gates"]["passed"] is True and "GATES: PASS" in capsys.readouterr().out
    assert rep["reasoning"]["cases"] == 8


@pytest.mark.parametrize("suite", ["extraction", "adversarial"])
def test_cli_other_suites(suite, capsys):
    assert main(["--suite", suite]) == 0
