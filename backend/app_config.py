"""APP backend configuration.

Loads .env from the repo root (one level above APP/).
All paths and feature flags live here so nothing else imports os.environ directly.
"""

from __future__ import annotations

import os
from pathlib import Path

# Headless-safe matplotlib: the reused renderers (plot_graph, render_plan_2d) run
# inside uvicorn worker threads, where the default GUI backend fails. Must be set
# before matplotlib is first imported anywhere — app_config is imported early.
os.environ.setdefault("MPLBACKEND", "Agg")

# ── .env loading (best-effort: python-dotenv optional) ───────────────────────
_REPO_ROOT = Path(__file__).resolve().parents[2]   # .../code
_ENV_FILE  = _REPO_ROOT / ".env"
try:
    from dotenv import load_dotenv
    load_dotenv(_ENV_FILE, override=False)
except ImportError:
    # python-dotenv not installed — caller must set env vars manually
    pass

# ── API credentials (from repo-root .env) ────────────────────────────────────
GEMINI_API_KEY     = os.getenv("GEMINI_API_KEY", "")
DEEPSEEK_API_KEY   = os.getenv("DEEPSEEK_API_KEY", "")
TENCENT_SECRET_ID  = os.getenv("TENCENT_SECRET_ID", "")
TENCENT_SECRET_KEY = os.getenv("TENCENT_SECRET_KEY", "")

# ── Paths ─────────────────────────────────────────────────────────────────────
_APP_DIR  = Path(__file__).resolve().parent          # .../APP/backend
DATA_DIR  = _APP_DIR / "data"                        # runtime sqlite + blobs
DB_PATH   = DATA_DIR / "app.db"

# ── Feature flags ─────────────────────────────────────────────────────────────
DEMO_MODE = os.getenv("APP_DEMO_MODE", "false").lower() in ("1", "true", "yes")
