"""pytest configuration — ensures APP/backend is at sys.path[0] before any test module
imports happen. This prevents CLAUDE/config.py from shadowing APP/backend/app_config.py
when pytest is run from the repo root (which adds CLAUDE/CLAUDE_V2 to the path via
pipeline_bridge). The backend uses app_config.py (not config.py) precisely to avoid
the clash, but we still pin the path here for store/main imports.
"""

import sys
from pathlib import Path

_BACKEND = Path(__file__).resolve().parents[1]

# Remove stale entry if present, then insert at front
if str(_BACKEND) in sys.path:
    sys.path.remove(str(_BACKEND))
sys.path.insert(0, str(_BACKEND))
