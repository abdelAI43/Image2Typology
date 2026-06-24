"""Track C — Hunyuan 3D client wrapper.

Thin adapter over ``pipeline_bridge.generate_mesh`` (which itself wraps
``CLAUDE/pipeline/hunyuan_client.generate_mesh``).

Responsibilities:
  - Accept the Track C request parameters and translate them to generate_mesh kwargs
  - Enforce a generous timeout (default 600 s — Pro jobs can take 5+ minutes)
  - Return a dict with the local GLB path and job status
  - Graceful fallback to the repo's existing test mesh when DEMO_MODE is True
    or the API errors/times out

The Tencent credentials (TENCENT_SECRET_ID, TENCENT_SECRET_KEY) are read from
app_config (which in turn reads the repo-root .env).  They are NOT accessed
directly in this module.
"""

from __future__ import annotations

import logging
import os
import threading
from pathlib import Path
from typing import Optional

import app_config

logger = logging.getLogger(__name__)

# ── Fallback mesh ─────────────────────────────────────────────────────────────
# In the full thesis tree, prefer the real Haussmann test meshes (higher quality).
_REPO_ROOT       = Path(__file__).resolve().parents[3]   # .../code (dev tree)
_FALLBACK_MESH   = _REPO_ROOT / "textured_mesh_hauss.glb"
_FALLBACK_MESH_S = _REPO_ROOT / "textured_mesh.glb"
_FALLBACK_MESH_V2 = _REPO_ROOT / "CLAUDE_V2" / "data" / "meshes" / "haussmannian" / "hauss001.glb"
# Clone-safe last resort: a tiny placeholder GLB tracked in the repo, so DEMO_MODE
# mesh generation works on a fresh clone without the big (gitignored) meshes.
_FALLBACK_MESH_LOCAL = Path(__file__).resolve().parents[1] / "fallbacks" / "placeholder.glb"

# Default timeout: Hunyuan Pro jobs take up to 5 min in practice; give extra headroom
DEFAULT_POLL_TIMEOUT_S: int = 600


def _fallback_mesh_path() -> str:
    """Return the path to the best available fallback GLB, or raise."""
    for candidate in (_FALLBACK_MESH, _FALLBACK_MESH_S, _FALLBACK_MESH_V2, _FALLBACK_MESH_LOCAL):
        if candidate.exists():
            logger.info("Hunyuan fallback: using cached mesh %s", candidate)
            return str(candidate)
    raise FileNotFoundError(
        "No fallback GLB found. Expected one of:\n"
        f"  {_FALLBACK_MESH}\n  {_FALLBACK_MESH_S}\n  {_FALLBACK_MESH_LOCAL}\n"
        "Place a GLB there or disable DEMO_MODE to use the live API."
    )


def generate_mesh_job(
    prompt: Optional[str] = None,
    image_path: Optional[str] = None,
    output_dir: Optional[str] = None,
    model: str = "3.1",
    face_count: int = 500_000,
    mode: str = "pro",
    result_format: str = "GLB",
    poll_timeout: int = DEFAULT_POLL_TIMEOUT_S,
    poll_interval: int = 5,
    progress_callback=None,
) -> dict:
    """Run a full Hunyuan 3D mesh generation job (submit → poll → download).

    Args:
        prompt:            Text description (mutually exclusive with image_path).
        image_path:        Local image path (mutually exclusive with prompt).
        output_dir:        Directory to save the GLB. Defaults to DATA_DIR/meshes/.
        model:             Hunyuan3D model version ("3.0" or "3.1").
        face_count:        Target polygon count (40 000–1 500 000).
        mode:              "pro" (quality) or "rapid" (speed).
        result_format:     "GLB" | "OBJ" | "STL" | "USDZ" | "FBX".
        poll_timeout:      Max seconds to wait for job completion.
        poll_interval:     Seconds between status polls.
        progress_callback: Optional callable(status, elapsed) for UI updates.

    Returns:
        dict with keys:
          - glb_path (str)  — absolute local path to the saved GLB
          - job_id   (str)  — Hunyuan job ID (or "DEMO" / "FALLBACK")
          - status   (str)  — "DONE" | "FAIL" | "TIMEOUT" | "DEMO" | "FALLBACK"
          - source   (str)  — "generated" | "cached"

    Fallback:
        Returns the cached test mesh when DEMO_MODE is True or when the API
        call fails / times out.  ``status`` and ``source`` reflect the fallback.
    """
    if output_dir is None:
        meshes_dir = app_config.DATA_DIR / "meshes"
        meshes_dir.mkdir(parents=True, exist_ok=True)
        output_dir = str(meshes_dir)

    if app_config.DEMO_MODE:
        logger.info("[DEMO_MODE] generate_mesh_job → returning cached fallback mesh")
        return {
            "glb_path": _fallback_mesh_path(),
            "job_id":   "DEMO",
            "status":   "DEMO",
            "source":   "cached",
        }

    # Validate credentials early so we fail fast with a clear message
    if not app_config.TENCENT_SECRET_ID or not app_config.TENCENT_SECRET_KEY:
        logger.warning(
            "Tencent credentials missing — falling back to cached mesh. "
            "Set TENCENT_SECRET_ID + TENCENT_SECRET_KEY in repo-root .env."
        )
        return {
            "glb_path": _fallback_mesh_path(),
            "job_id":   "NO_CREDENTIALS",
            "status":   "FALLBACK",
            "source":   "cached",
        }

    try:
        from pipeline_bridge import generate_mesh  # type: ignore[import]

        logger.info(
            "generate_mesh_job: mode=%s model=%s faces=%d prompt=%.50s image=%s",
            mode, model, face_count,
            (prompt or "")[:50], image_path,
        )

        glb_path = generate_mesh(
            prompt=prompt,
            image_path=image_path,
            output_dir=output_dir,
            model=model,
            face_count=face_count,
            mode=mode,
            result_format=result_format,
            poll_interval=poll_interval,
            poll_timeout=poll_timeout,
            progress_callback=progress_callback,
        )

        logger.info("generate_mesh_job DONE → %s", glb_path)
        return {
            "glb_path": glb_path,
            "job_id":   _extract_job_id(glb_path),
            "status":   "DONE",
            "source":   "generated",
        }

    except Exception as exc:
        logger.warning(
            "generate_mesh_job failed (%s) — returning cached fallback mesh", exc
        )
        return {
            "glb_path": _fallback_mesh_path(),
            "job_id":   "ERROR",
            "status":   "FALLBACK",
            "source":   "cached",
        }


# ── Internal helpers ──────────────────────────────────────────────────────────

def _extract_job_id(glb_path: str) -> str:
    """Best-effort: extract the Hunyuan job ID from the output file stem."""
    stem = Path(glb_path).stem
    # Hunyuan saves files as <job_id>.glb or <job_id>/model.glb
    return stem if stem else "unknown"
