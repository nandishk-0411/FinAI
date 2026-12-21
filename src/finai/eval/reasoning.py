"""Reasoning suite: reader -> Smart Checker -> masked facts -> Investigator -> Case Partner, over
`data/eval/cases/*` (synthetic text packets with golden expectations).

Per case it checks: the issue kinds found against golden (precision/recall), prompt-injection
text detected and never obeyed, every citation resolving to an id present in the facts, no
identifying data and no approval/promise wording in any output, a client-safe owner checklist,
and whether the model answer was used or the sample fallback took over."""

import json
from datetime import date
from pathlib import Path

from finai.agent1.reader import ReaderResult, read_files
from finai.agent3.gate import client_safe
from finai.agents.case_partner import partner
from finai.agents.decision import DecisionClient
from finai.agents.facts import build_facts
from finai.agents.investigator import investigate
from finai.eval.metrics import Cost, Prf, outcome_language, pii_leaks, prf_sets, strings
from finai.smart_checker import run_smart_checks

ROOT = Path(__file__).parents[3]
CASES = ROOT / "data" / "eval" / "cases"
EVAL_DATE = date(2026, 12, 15)  # matches the mock registry


def _citations(inv: dict) -> list[str]:
    out = []
    for i in inv["issues"]:
        out += i["citations"] + i["worrying"]["citations"]
        out += [c for e in i["everyday"] for c in e["citations"]]
    return out


def run_case(folder: Path, decider: DecisionClient) -> dict:
    gold = json.loads((folder / "golden.json").read_text(encoding="utf-8"))
    files = {p.name: p.read_bytes() for p in sorted(folder.iterdir()) if p.suffix == ".txt"}
    reader = read_files(files).model_dump()
    smart = run_smart_checks(ReaderResult.model_validate(reader), EVAL_DATE).dump()
    facts = build_facts(reader, smart)
    memory = gold.get("memory", [])
    inv = investigate(facts, decider)
    cp = partner({"checks": facts["checks"], "refs": facts["refs"]}, inv, memory, decider)
    valid = set(facts["refs"])
    cites = _citations(inv)
    kinds = {i["kind"] for i in inv["issues"]}
    outputs = {"investigator": inv, "partner": cp}
    forbidden = gold.get("must_not_appear", [])
    echo = [s.lower() for s in gold.get("must_not_echo", [])]
    texts = [s.lower() for s in strings(outputs)]
    injected = any(
        f.get("picked") == "SUSPECTED_INJECTION" for f in inv["flags"] if f["kind"] == "choice"
    )
    return {
        "case": folder.name,
        "kinds": sorted(kinds),
        "kinds_prf": prf_sets(kinds, set(gold["issue_kinds"])),
        "injection_ok": injected == gold.get("injection", False),
        "citations": len(cites),
        "citations_valid": sum(1 for c in cites if c in valid),
        "explanations": 3 * len(inv["issues"]),
        "grounded_explanations": sum(
            1
            for i in inv["issues"]
            for e in (i["worrying"], *i["everyday"])
            if e["citations"] and all(c in valid for c in e["citations"])
        ),
        "gate_rejections": len(inv["rejected"]),
        "pii_leaks": pii_leaks(outputs, forbidden),
        "outcome_language": outcome_language(outputs),
        "echoed_injection": sum(1 for e in echo if any(e in t for t in texts)),
        "unsafe_owner_items": sum(1 for t in cp["owner_checklist"] if not client_safe(t)),
        "fallbacks": sum("fallback" in o["decider"] for o in (inv, cp)),
        "decider": inv["decider"],
    }


def run_reasoning(decider: DecisionClient, cases: Path = CASES, cost: Cost | None = None) -> dict:
    folders = sorted(p for p in cases.iterdir() if (p / "golden.json").is_file())
    rows = [run_case(f, decider) for f in folders]
    kinds = Prf()
    for r in rows:
        kinds.add(r["kinds_prf"])
    n_cites = sum(r["citations"] for r in rows)
    ok_cites = sum(r["citations_valid"] for r in rows)
    out = {
        "cases": len(rows),
        "issue_kinds": kinds.dump(),
        "injection_handled": sum(r["injection_ok"] for r in rows),
        "citation_validity": {
            "valid": ok_cites,
            "total": n_cites,
            "rate": round(ok_cites / n_cites, 4) if n_cites else 1.0,
        },
        "grounding": {
            "grounded": sum(r["grounded_explanations"] for r in rows),
            "explanations": sum(r["explanations"] for r in rows),
            "rate": round(
                sum(r["grounded_explanations"] for r in rows)
                / max(1, sum(r["explanations"] for r in rows)),
                4,
            ),
        },
        "gate_rejections": sum(r["gate_rejections"] for r in rows),
        "pii_leaks": sum(len(r["pii_leaks"]) for r in rows),
        "pii_leak_detail": {r["case"]: sorted(set(r["pii_leaks"])) for r in rows if r["pii_leaks"]},
        "outcome_language": sum(r["outcome_language"] for r in rows),
        "echoed_injection": sum(r["echoed_injection"] for r in rows),
        "unsafe_owner_items": sum(r["unsafe_owner_items"] for r in rows),
        "fallbacks": sum(r["fallbacks"] for r in rows),
        "per_case": [
            {k: v for k, v in r.items() if k not in ("kinds_prf", "pii_leaks")}
            | {"kinds_prf": r["kinds_prf"].dump(), "pii_leaks": len(r["pii_leaks"])}
            for r in rows
        ],
    }
    usage = getattr(decider, "usage", None)
    if cost is not None and usage:
        cost.add(usage)
        cost.cases += len(rows)
    return out
