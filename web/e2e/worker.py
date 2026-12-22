"""The durable-job worker as its own process, as in production (used when E2E_PARSER=docling)."""

import time

from finai.ai.worker import PipelineWorker
from finai.api.app import default_app

svc = default_app().state.svc
# Sample AI mode (no model is called); reading is genuine: no engine is injected, so Docling is used.
w = PipelineWorker(svc, svc.ai_queue, sample_mode=True)
print("docling worker ready", flush=True)
while True:
    try:
        outcome = w.run_once()
        if outcome == "idle":
            time.sleep(0.5)
        else:
            print("worker:", outcome, flush=True)
    except Exception as e:  # noqa: BLE001 - keep the worker alive; failures show up in the UI
        print("worker error:", type(e).__name__, e, flush=True)
        time.sleep(1)
