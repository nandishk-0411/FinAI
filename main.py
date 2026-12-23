"""Vercel entrypoint for the existing FastAPI application and compiled React portal."""

import sys
import time
from pathlib import Path

_began = time.perf_counter()
ROOT = Path(__file__).resolve().parent
# Keep the src-layout importable even when the Python builder installs only dependencies.
sys.path.insert(0, str(ROOT / "src"))

from finai.api.app import default_app  # noqa: E402

_loaded = time.perf_counter()
app = default_app(frontend_dir=ROOT / "web" / "dist")
print(  # how long a sleeping copy of the server keeps its first visitor waiting
    f"server copy started: code {_loaded - _began:.1f} s, database and set-up "
    f"{time.perf_counter() - _loaded:.1f} s",
    flush=True,
)
