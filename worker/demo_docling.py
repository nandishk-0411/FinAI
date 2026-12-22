"""End-to-end proof on SYNTHETIC scans with REAL Docling + OCR:

    Upload -> durable job -> Docling (+OCR where needed) -> structured extraction -> privacy masking
    -> AI Investigator -> Case Partner briefing -> Officer review

    .venv\\Scripts\\python worker\\demo_docling.py

Includes a NEGATIVE CONTROL: the same pipeline on a case whose scanned GST certificate carries a
different legal name must produce a different finding. If findings did not change, the agents
would not be reading the document. Nothing leaves this machine; no model provider is configured
(the investigator runs its rule-based path), no paid service is used.
"""

import json
import os
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]
os.environ.setdefault("FINAI_PARSER", "docling")

from fastapi.testclient import TestClient  # noqa: E402
from tests.ai import synth  # noqa: E402
from tests.api.apihelp import PW, make_settings, signup  # noqa: E402

from finai.ai.capabilities import summary  # noqa: E402
from finai.ai.worker import PipelineWorker  # noqa: E402
from finai.api.app import create_app  # noqa: E402

PHONE, AADHAAR = "9876543210", "2345 6789 0123"


def run_case(name: str, legal_name: str, tmp: Path) -> dict:
    cfg = make_settings(
        tmp,
        ai_pipeline=True,
        demo_mode=True,
        seed_demo=True,
        seed_demo_cases=False,
        seed_password=PW,
    )
    cfg.db_path = str(tmp / "demo.db")
    app = create_app(settings=cfg, workspace=tmp)
    c = TestClient(app)
    owner = signup(c, "client", "owner@example.com", "Asha Owner")
    officer = signup(c, "officer", "off@example.com", "Meera Officer")
    aid = c.post(
        "/api/applications",
        headers=owner,
        json={"business_name": "Test Traders", "journey_type": "full_onboarding"},
    ).json()["id"]
    gst_lines = [
        ln.replace("Legal Name: Test Traders", f"Legal Name: {legal_name}")
        for ln in synth.GST_LINES
    ] + [f"Mobile: {PHONE}", f"Contact Aadhaar: {AADHAAR}"]
    bank = [
        "Bank Statement of Account",
        "Account Number: 123456789012",
        "Opening Balance  10,000.00",
        "Deposit  5,000.00",
        "Withdrawal  1,000.00",
        "Closing Balance  14,000.00",
    ]
    files = {  # scanned image, scanned PDF with a table, digital PDF
        "pan_card_scan.png": ("image/png", synth.png(synth.page_image(synth.PAN_LINES, rotate=2))),
        "gst_certificate_scan.pdf": ("application/pdf", synth.scanned_pdf([gst_lines])),
        "bank_statement_scan.pdf": ("application/pdf", synth.scanned_pdf([bank])),
    }
    t0 = time.perf_counter()
    for fname, (ct, data) in files.items():
        r = c.post(
            f"/api/applications/{aid}/documents", headers=owner, files={"file": (fname, data, ct)}
        ).json()
        print(
            f"   [{name}] upload {fname}: stage={r['stage']}  (job queued, request returned immediately)"
        )
    q = app.state.svc.ai_queue
    w = PipelineWorker(app.state.svc, q)  # no injected engine: Docling is the primary parser
    print(f"   [{name}] queue={q.stats()}  capabilities: {summary()}")
    print(f"   [{name}] worker results: {w.drain()} in {time.perf_counter() - t0:.0f}s")
    db = app.state.svc.db
    docs = []
    for row in db.run(
        "SELECT document_id, doc_type, result_json FROM document_extractions WHERE application_id=?",
        (aid,),
    ):
        j = json.loads(row["result_json"])
        rd = j["read"]
        docs.append((row["doc_type"], rd))
        print(
            f"   [{name}] {row['doc_type']:<15} parser={rd['parser']} engine={rd['engine']} "
            f"pages={[(p['page'], p['method'], p['mean_confidence']) for p in rd['pages']]} tables={len(rd['tables'])} status={rd['status']}"
        )
    stored = json.dumps([d for _, d in docs], ensure_ascii=False)
    masked_ok = PHONE not in stored and AADHAAR not in stored and "234567890123" not in stored
    print(
        f"   [{name}] privacy: raw phone/Aadhaar absent from stored extraction -> {masked_ok}; masked sample: "
        f"{[ln['text'] for _, d in docs for ln in d['lines'] if 'Mobile' in ln['text'] or 'Aadhaar' in ln['text']][:2]}"
    )
    v = c.get(f"/api/officer/applications/{aid}/ai", headers=officer).json()
    print(
        f"   [{name}] investigator={v['investigator']['status']} human_review_required={v['human_review_required']}"
    )
    checks = {k["detail"]: k["status"] for k in v["checks"]}
    for k in v["checks"][:6]:
        print(f"       [{k['status']}] {k['detail']}")
    print("   briefing questions:", json.dumps(v["briefing"]["follow_up_questions"])[:300])
    fields = [
        (d["type"], f["name"], f["observed"], f["evidence_id"])
        for d in v["documents"]
        for f in d["fields"]
    ]
    return {
        "checks": checks,
        "fields": fields,
        "masked_ok": masked_ok,
        "findings": v["investigator"],
    }


def main() -> None:
    print("== A. Case with consistent documents")
    a = run_case("A", "Test Traders", Path(tempfile.mkdtemp(prefix="kycbot-demoA-")))
    print("== B. NEGATIVE CONTROL: only the scanned GST certificate's legal name changed")
    b = run_case("B", "Different Name Enterprises", Path(tempfile.mkdtemp(prefix="kycbot-demoB-")))
    changed = a["checks"] != b["checks"] or a["fields"] != b["fields"]
    name_a = [f for f in a["fields"] if f[0] == "gst_certificate" and "name" in f[1]]
    name_b = [f for f in b["fields"] if f[0] == "gst_certificate" and "name" in f[1]]
    print("== Evidence that the agents consume real extracted text")
    print("   A gst name field:", name_a[:1])
    print("   B gst name field:", name_b[:1])
    print("   findings differ between A and B:", changed)
    print("   masking held in both cases:", a["masked_ok"] and b["masked_ok"])
    assert a["masked_ok"] and b["masked_ok"], "a phone or Aadhaar number was stored unmasked"
    assert changed and name_a != name_b, (
        "negative control failed: findings did not follow the document"
    )
    print("== Done. Nothing was decided: a bank officer must make the decision.")


if __name__ == "__main__":
    main()
