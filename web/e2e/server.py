"""Clean KYCBOT server for the Playwright run: empty database, demo accounts only, local vault."""

import os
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
    FINAI_JWT_SECRET="e2e-" + "s" * 48,
    FINAI_DB_PATH=str(data / "e2e.db"),
    FINAI_UPLOADS_DIR=str(data / "uploads"),
    FINAI_JWT_MINUTES=os.environ.get("E2E_JWT_MINUTES", "15"),
)
import uvicorn  # noqa: E402

from finai.api.app import default_app  # noqa: E402

uvicorn.run(
    default_app(frontend_dir=ROOT / "web" / "dist"),
    host="127.0.0.1",
    port=int(os.environ.get("E2E_PORT", "8765")),
)
