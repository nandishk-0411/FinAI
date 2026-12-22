"""Local end-to-end demonstration on SYNTHETIC documents: upload -> worker -> officer review.

    .venv\\Scripts\\python worker\\demo.py            # rule-based, no model
    .venv\\Scripts\\python worker\\demo.py --sample   # explicit sample adapter (labelled SAMPLE)
    set FINAI_LLM_PROVIDER=ollama & set FINAI_LLM_MODEL=qwen2.5:7b & python worker\\demo.py

Real OCR (RapidOCR) runs on the scanned files. Nothing leaves this machine unless you configure a
hosted provider AND set FINAI_AI_EXTERNAL=1, which this script never does for you.
"""

import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from fastapi.testclient import TestClient  # noqa: E402
from tests.ai import synth  # noqa: E402
from tests.api.apihelp import PW, make_settings, signup  # noqa: E402

from finai.ai.llm import transport_from_env  # noqa: E402
from finai.ai.ocr import make_engine  # noqa: E402
from finai.ai.worker import PipelineWorker  # noqa: E402
from finai.api.app import create_app  # noqa: E402


def main() -> None:
    sample = "--sample" in sys.argv
    tmp = Path(tempfile.mkdtemp(prefix="kycbot-demo-"))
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
    owner, officer = (
        signup(c, "client", "owner@example.com", "Asha Owner"),
        signup(c, "officer", "off@example.com", "Meera Officer"),
    )
    aid = c.post(
        "/api/applications",
        headers=owner,
        json={"business_name": "Test Traders", "journey_type": "full_onboarding"},
    ).json()["id"]

    files = {
        "gst_certificate.pdf": (
            "application/pdf",
            synth.digital_pdf([synth.GST_LINES]),
        ),  # digital: no OCR
        "pan_card_scan.png": (
            "image/png",
            synth.png(synth.page_image(synth.PAN_LINES, rotate=2)),
        ),  # scanned image
        "bank_statement_scan.pdf": (
            "application/pdf",
            synth.scanned_pdf(
                [
                    [
                        "Bank Statement of Account",
                        "Opening Balance  10,000.00",
                        "Deposit  5,000.00",
                        "Closing Balance  15,000.00",
                    ]
                ]
            ),
        ),
    }
    print(f"== 1. Upload ({len(files)} files): each call returns immediately, work is queued")
    for name, (ct, data) in files.items():
        r = c.post(
            f"/api/applications/{aid}/documents", headers=owner, files={"file": (name, data, ct)}
        ).json()
        print(f"   {name}: stage={r['stage']}")
    q = app.state.svc.ai_queue
    print("   queue:", q.stats())

    print("== 2. Worker (real OCR) processes the queue")
    w = PipelineWorker(
        app.state.svc,
        q,
        engine=make_engine("auto"),
        transport=None if sample else transport_from_env(),
        sample_mode=sample,
    )
    print(
        "   results:",
        w.drain(),
        "| ocr engine:",
        w.engine.name,
        "| mode:",
        "sample" if sample else (w.transport.mode if w.transport else "rule_based"),
    )

    print("== 3. Owner sees real stages")
    print(
        "  ",
        [
            (d["file"], d["state"])
            for d in c.get(f"/api/applications/{aid}/processing", headers=owner).json()["documents"]
        ],
    )

    print("== 4. Officer review")
    v = c.get(f"/api/officer/applications/{aid}/ai", headers=officer).json()
    print(
        f"   AI mode={v['mode']} investigator={v['investigator']['status']} human_review_required={v['human_review_required']}"
    )
    for d in v["documents"]:
        pages = ", ".join(f"p{p['page']}:{p['method']}" for p in d["pages"])
        print(f"   - {d['type']} [{d['status']}] pages: {pages}")
        for f in d["fields"][:4]:
            print(
                f"       {f['name']} = {f['observed']!r}  uncertainty={f['reading_uncertainty']:.2f}  {f['verification']}  evidence={f['evidence_id']}"
            )
    print("   checks:")
    for k in v["checks"][:8]:
        print(f"       [{k['status']}] {k['detail']}")
    print("   briefing questions:", json.dumps(v["briefing"]["follow_up_questions"], indent=None))
    print("== Done. Nothing was decided: a bank officer must make the decision.")


if __name__ == "__main__":
    main()
