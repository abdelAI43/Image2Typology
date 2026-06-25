"""Configuration: loads API keys from .env, env vars, or SecretKey.csv fallback."""

import logging
import os
import csv
from pathlib import Path

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Load .env file (simple parser — no extra dependency needed)
# ---------------------------------------------------------------------------
_project_root = Path(__file__).resolve().parent.parent
_env_path = _project_root / ".env"

if _env_path.exists():
    with open(_env_path, "r") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, _, value = line.partition("=")
            key, value = key.strip(), value.strip()
            # Only set if not already in environment (env vars take precedence)
            if key not in os.environ:
                os.environ[key] = value
    logger.debug("Loaded .env from %s", _env_path)

# ---------------------------------------------------------------------------
# Tencent Cloud credentials
# ---------------------------------------------------------------------------
TENCENT_SECRET_ID = os.environ.get("TENCENT_SECRET_ID", "")
TENCENT_SECRET_KEY = os.environ.get("TENCENT_SECRET_KEY", "")

# Fallback: load from CSV if env vars not set
if not TENCENT_SECRET_ID or not TENCENT_SECRET_KEY:
    csv_path = _project_root / "material" / "SecretKey.csv"
    if csv_path.exists():
        with open(csv_path, "r", encoding="utf-8-sig") as f:
            reader = csv.DictReader(f)
            row = next(reader, None)
            if row:
                TENCENT_SECRET_ID = row.get("SecretId", "")
                TENCENT_SECRET_KEY = row.get("SecretKey", "")
                logger.debug("Loaded credentials from SecretKey.csv")

if TENCENT_SECRET_ID:
    logger.debug("Tencent credentials loaded (ID starts with %s...)", TENCENT_SECRET_ID[:8])
else:
    logger.warning("No Tencent credentials found — Hunyuan API calls will fail")

# ---------------------------------------------------------------------------
# Pipeline defaults
# ---------------------------------------------------------------------------
DEFAULT_TARGET_HEIGHT = 12.0  # meters
DEFAULT_FLOOR_HEIGHT = 3.0    # floor-to-floor height
DEFAULT_SLICE_OFFSET = 0.3    # offset above slab for slicing (slice just above floor level)
SIMPLIFY_TOLERANCE = 0.05     # Shapely polygon simplification

# Coherence thresholds
MAX_CENTROID_DRIFT = 0.5      # meters
MAX_AREA_VARIANCE = 0.30      # 30%
MIN_OPENING_RATIO = 0.20      # 20%
MAX_OPENING_RATIO = 0.40      # 40%

# Paths
EXPERIMENTS_DIR = Path(__file__).resolve().parent / "experiments"
