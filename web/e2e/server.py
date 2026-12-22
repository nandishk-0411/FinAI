"""Clean KYCBOT server for the Playwright run: empty database, demo accounts only, local vault."""

import atexit
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
data = Path(os.environ.get("E2E_DATA") or tempfile.mkdtemp(prefix="kycbot-e2e-"))
os.environ.update(
    FINAI_DEMO_MODE="1",
    FINAI_SEED_DEMO="1",
    FINAI_SEED_DEMO_CASES="0",
    FINAI_SEED_SYNTHETIC="0",
    FINAI_SEED_PASSWORD=os.environ.get("E2E_PASSWORD", "E2e-Passw0rd!x"),
    FINAI_ORIGINAL_VIEW="1",
    FINAI_AI_PIPELINE="1",
    FINAI_PARSER=os.environ.get(
        "E2E_PARSER", "legacy"
    ),  # fast text-layer reader; set E2E_PARSER=docling for real OCR
    FINAI_JWT_SECRET="e2e-" + "s" * 48,
    FINAI_DB_PATH=str(data / "e2e.db"),
    FINAI_UPLOADS_DIR=str(data / "uploads"),
    FINAI_JWT_MINUTES=os.environ.get("E2E_JWT_MINUTES", "15"),
)
import threading  # noqa: E402
import time  # noqa: E402

import uvicorn  # noqa: E402

from finai.ai.worker import PipelineWorker  # noqa: E402
from finai.api.app import default_app  # noqa: E402

app = default_app(frontend_dir=ROOT / "web" / "dist")


def _work() -> None:
    """The real durable-job worker (sample AI mode, text-layer reading) next to the API, so the
    stage timeline, supervisor and assignment run exactly as in production."""
    svc = app.state.svc
    w = PipelineWorker(svc, svc.ai_queue, sample_mode=True)
    while True:
        try:
            if w.run_once() == "idle":
                time.sleep(0.5)
        except Exception:  # noqa: BLE001 - keep the e2e worker alive; failures show up in the UI
            time.sleep(1)


if os.environ["FINAI_PARSER"] == "docling":
    # Docling is heavy: run it in its own process so the API keeps answering, as in production.
    child_env = {**os.environ, "FINAI_SEED_DEMO": "0", "PYTHONPATH": str(ROOT / "src")}
    worker = subprocess.Popen(
        [sys.executable, str(Path(__file__).with_name("worker.py"))], env=child_env
    )
    atexit.register(worker.kill)
else:
    threading.Thread(target=_work, daemon=True).start()


uvicorn.run(
    app,
    host="127.0.0.1",
    port=int(os.environ.get("E2E_PORT", "8765")),
)
