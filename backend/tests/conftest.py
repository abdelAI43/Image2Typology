"""pytest configuration.

1. Pins APP/backend at sys.path[0] before any test imports (prevents a vendored config.py
   from shadowing APP/backend/app_config.py when pytest runs from the repo root).
2. ISOLATES every test from the real app DB + blob store by pointing DATA_DIR / DB_PATH
   at a throwaway temp dir — so test runs NEVER pollute the live session list in the UI.
   This must happen before store builds its engine or main.py mounts /files.
"""

import sys
import tempfile
from pathlib import Path

_BACKEND = Path(__file__).resolve().parents[1]

# Remove stale entry if present, then insert at front
if str(_BACKEND) in sys.path:
    sys.path.remove(str(_BACKEND))
sys.path.insert(0, str(_BACKEND))

# ── Isolate tests from the live DB + blobs ──────────────────────────────────────
import app_config  # noqa: E402

_TMP = Path(tempfile.mkdtemp(prefix="thesis_test_"))
app_config.DATA_DIR = _TMP
app_config.DB_PATH = _TMP / "test_app.db"

import store  # noqa: E402

store._engine = None  # force the engine to bind to the temp DB on first use
