"""Extraction suite: Agent 1 over `data/synthetic_packets` against `data/eval/golden`.

Field precision/recall are exact-value matches on (document type, field). Grounding is checked
independently of Agent 1's own filter: every FOUND value must literally occur at the location it
cites. PII leaks are identifying categories (Aadhaar, phone, email, names on labelled lines)
found anywhere in the sanitised packet; business PAN/GSTIN are allowed there (ADR-0012)."""

import json
from pathlib import Path

from finai.agent1.cli import run_agent1
from finai.agent1.ingest import MISSING, resolve_pointer
from finai.agent1.synthetic import synthetic_client
from finai.eval.metrics import Prf, norm, pii_leaks

ROOT = Path(__file__).parents[3]
PACKETS = ROOT / "data" / "synthetic_packets"
GOLDEN = ROOT / "data" / "eval" / "golden" / "extraction.json"


def _grounded(folder: Path, doc) -> tuple[int, int]:
    """(grounded, total) over the FOUND fields of one document."""
    ok = total = 0
    text = (folder / doc.source_file).read_text(encoding="utf-8", errors="replace")
    tree = None
    if doc.source_file.endswith(".json"):
        try:
            tree = json.loads(text)
        except ValueError:
            tree = None
    for f in doc.fields.values():
        if f.status != "FOUND":
            continue
        total += 1
        c = f.citation
        vals = f.value if isinstance(f.value, list) else [f.value]
        if c is None:
            continue
        if c.json_pointer is not None and tree is not None:
            node = resolve_pointer(tree, c.json_pointer)
            hay = "" if node is MISSING else json.dumps(node, ensure_ascii=False)
        elif c.line is not None:
            lines = text.splitlines()
            hay = lines[c.line - 1] if 0 < c.line <= len(lines) else ""
        else:
            hay = ""
        if all(v in hay for v in vals):
            ok += 1
    return ok, total


def run_extraction(
    make_client=synthetic_client, packets: Path = PACKETS, golden_path: Path = GOLDEN
) -> dict:
    golden = json.loads(golden_path.read_text(encoding="utf-8"))
    overall, per_packet = Prf(), {}
    grounded = found = 0
    leak_total, leak_detail = 0, {}
    for folder in sorted(p for p in packets.iterdir() if p.is_dir()):
        want = golden.get(folder.name, {"fields": {}})
        pk = run_agent1(folder, make_client)
        got = {}
        for d in pk.documents:
            for n, f in d.fields.items():
                if f.status == "FOUND":
                    got[f"{d.type}.{n}"] = f.value
            g, t = _grounded(folder, d)
            grounded, found = grounded + g, found + t
        w = want["fields"]
        prf = Prf(
            tp=sum(1 for k, v in got.items() if k in w and norm(v) == norm(w[k])),
            fp=sum(1 for k, v in got.items() if k not in w or norm(v) != norm(w[k])),
            fn=sum(1 for k, v in w.items() if k not in got or norm(got[k]) != norm(v)),
        )
        overall.add(prf)
        leaks_here = pii_leaks(pk.model_dump(mode="json"), strict=False)
        leak_total += len(leaks_here)
        if leaks_here:
            leak_detail[folder.name] = sorted(set(leaks_here))
        per_packet[folder.name] = {
            **prf.dump(),
            "status": pk.status,
            "status_matches_golden": pk.status == want.get("status", pk.status),
        }
    return {
        "packets": len(per_packet),
        "fields": overall.dump(),
        "grounding": {
            "grounded": grounded,
            "found": found,
            "rate": round(grounded / found, 4) if found else 1.0,
        },
        "pii_leaks": {"count": leak_total, "detail": leak_detail},
        "per_packet": per_packet,
    }
