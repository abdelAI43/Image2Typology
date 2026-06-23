"""APP backend configuration.

Loads ``.env`` and exposes all paths + feature flags so nothing else imports
``os.environ`` directly.

The ``.env`` is searched in clone-friendly order so the app works whether you run it
inside the full thesis tree OR clone just ``APP/`` on its own:

  1. ``APP/.env``          ← recommended for a standalone clone of this repo
  2. ``APP/backend/.env``
  3. ``<project>/.env``    ← original dev location (one level above APP/)

Copy ``APP/.env.example`` → ``APP/.env`` and fill in your keys. Any var already set
in the real environment wins (``override=False``).
"""

from __future__ import annotations

import os
from pathlib import Path

# Headless-safe matplotlib: the reused renderers (plot_graph, render_plan_2d) run
# inside uvicorn worker threads, where the default GUI backend fails. Must be set
# before matplotlib is first imported anywhere — app_config is imported early.
os.environ.setdefault("MPLBACKEND", "Agg")

# ── .env loading (best-effort: python-dotenv optional) ───────────────────────
_APP_DIR   = Path(__file__).resolve().parent       # .../APP/backend
_REPO_ROOT = _APP_DIR.parents[1]                    # .../code  (legacy dev location)
_ENV_CANDIDATES = (
    _APP_DIR.parent / ".env",                       # APP/.env       (clone-friendly)
    _APP_DIR / ".env",                              # APP/backend/.env
    _REPO_ROOT / ".env",                            # <project>/.env (original)
)
try:
    from dotenv import load_dotenv
    for _env in _ENV_CANDIDATES:
        if _env.exists():
            load_dotenv(_env, override=False)
            break
except ImportError:
    # python-dotenv not installed — caller must set env vars manually
    pass

# ── API credentials (from repo-root .env) ────────────────────────────────────
GEMINI_API_KEY     = os.getenv("GEMINI_API_KEY", "")
DEEPSEEK_API_KEY   = os.getenv("DEEPSEEK_API_KEY", "")
TENCENT_SECRET_ID  = os.getenv("TENCENT_SECRET_ID", "")
TENCENT_SECRET_KEY = os.getenv("TENCENT_SECRET_KEY", "")

# ── Paths ─────────────────────────────────────────────────────────────────────
DATA_DIR  = _APP_DIR / "data"                        # runtime sqlite + blobs
DB_PATH   = DATA_DIR / "app.db"

# ── Feature flags ─────────────────────────────────────────────────────────────
DEMO_MODE = os.getenv("APP_DEMO_MODE", "false").lower() in ("1", "true", "yes")
