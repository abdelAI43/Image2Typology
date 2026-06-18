"""Scripted end-to-end DEMO dry-run — the recordable backup for the defense.

Runs the WHOLE pipeline headless in DEMO_MODE (no DeepSeek / Gemini / Hunyuan
network calls): real CLIP classifies a real Haussmann photo, then the deterministic
planner is driven turn-by-turn through footprint → retrieve → solve → render_cad →
build_3d → export_3dm. Prints a narrated transcript and leaves a complete, polished
session in the SQLite DB that you can open in the UI and screen-record as a guaranteed
fallback.

Run:
    cd APP/backend && python scripts/demo_dry_run.py
Then open the printed session in the frontend (npm run dev) to record it.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

# DEMO_MODE before any backend import (app_config reads it at import time).
os.environ["APP_DEMO_MODE"] = "true"

# Windows consoles default to cp1252; force UTF-8 so the transcript can't crash on arrows.
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

_BACKEND = Path(__file__).resolve().parents[1]          # APP/backend
_REPO    = Path(__file__).resolve().parents[3]          # repo root (.../code)
sys.path.insert(0, str(_BACKEND))

import app_config                                        # noqa: E402
app_config.DEMO_MODE = True

from fastapi.testclient import TestClient                # noqa: E402
import main                                              # noqa: E402

HAUSS_IMG = _REPO / "CLAUDE_V2" / "data" / "typology_images" / "haussmannian" / "Haussmann-Architecture.jpg"

TURNS = [
    "footprint 12 x 10 m",
    "retrieve the typology graph",
    "solve the layout",
    "render the CAD plan",
    "build the 3D model",
    "export to Rhino",
]


def _events(text: str) -> list[dict]:
    out = []
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("data:"):
            out.append(json.loads(line[len("data:"):].strip()))
    return out


def main_run() -> int:
    print("=" * 72)
    print("DEMO DRY-RUN — From Image to Typology (DEMO_MODE, no network)")
    print("=" * 72)

    with TestClient(main.app) as client:
        sid = client.post("/api/chat/sessions",
                          json={"title": "DEMO — Haussmannian etage noble"}).json()["id"]
        print(f"\nSession: {sid}\n")

        # Typology from a real Haussmann facade (real CLIP — local, runs in DEMO_MODE too)
        if not HAUSS_IMG.exists():
            print(f"!! Haussmann image not found at {HAUSS_IMG}")
            return 1
        with open(HAUSS_IMG, "rb") as fh:
            r = client.post("/api/tools/classify_typology",
                            data={"session_id": sid},
                            files={"image": ("hauss.jpg", fh, "image/jpeg")})
        cls = r.json()
        print(f"  classify_typology  → {cls['typology']} "
              f"({cls['confidence']*100:.0f}% raw, "
              f"{cls['normalized_scores'].get(cls['typology'],0)*100:.0f}% normalized)")

        # Drive the deterministic planner turn-by-turn
        for msg in TURNS:
            resp = client.post("/api/chat", json={"session_id": sid, "message": msg})
            evs = _events(resp.text)
            tool = next((e for e in evs if e["type"] == "tool_result"), None)
            if tool:
                a = tool["artifact"]
                extra = ""
                if a.get("payload_json"):
                    pj = a["payload_json"]
                    extra = f"  [{pj.get('mode') or pj.get('format') or pj.get('kind') or ''}]".rstrip()
                print(f"  {tool['tool_name']:<22} → {a['type']:<9} {a['id'][:12]}…{extra}")
            else:
                txt = next((e["content"] for e in evs if e["type"] == "token"), "")
                print(f"  (no tool)              → {txt[:60]}")

        arts = client.get(f"/api/chat/sessions/{sid}/artifacts").json()
        by_type: dict[str, int] = {}
        for a in arts:
            by_type[a["type"]] = by_type.get(a["type"], 0) + 1
        print(f"\nArtifacts produced: {by_type}")

        exported = [a for a in arts if (a.get("payload_json") or {}).get("format") == "3dm"]
        glb = [a for a in arts if a["type"] == "model3d" and (a.get("file_path") or "").endswith(".glb")]
        ok = bool(glb) and bool(exported) and "cad_image" in by_type and "plan2d" in by_type
        print(f"\nGLB model: {'yes' if glb else 'NO'} | Rhino .3dm export: {'yes' if exported else 'NO'}")
        print(f"\n{'PASS' if ok else 'INCOMPLETE'} — open session {sid} in the UI to record the walkthrough.")
        return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main_run())
