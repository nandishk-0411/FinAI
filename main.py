"""Vercel entrypoint for the existing FastAPI application and compiled React portal."""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
# Keep the src-layout importable even when the Python builder installs only dependencies.
sys.path.insert(0, str(ROOT / "src"))

from finai.api.app import default_app  # noqa: E402

app = default_app(frontend_dir=ROOT / "web" / "dist")
