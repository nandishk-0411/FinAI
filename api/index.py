"""Vercel entrypoint: exposes the FastAPI `app`. Serverless disk is /tmp only, so offline mode
(no SUPABASE_*) is ephemeral; with Supabase configured nothing important lives on disk."""

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
os.environ.setdefault("FINAI_DB_PATH", "/tmp/finai.db")
os.environ.setdefault("FINAI_UPLOADS_DIR", "/tmp/uploads")
os.environ.setdefault("FINAI_SEED_SYNTHETIC", "0")

from finai.api.app import create_app  # noqa: E402
from finai.config import Settings  # noqa: E402

app = create_app(settings=Settings.from_env(), ocr=None, seed=False)
