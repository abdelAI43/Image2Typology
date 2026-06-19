"""Track B — CV Plan-image → 3D endpoint.

Router prefix: /api/cv
Endpoint: POST /api/cv/plan_image_to_3d

The orchestrator (main.py) will include this router. During this track's
development we do NOT edit main.py; tests instantiate a local FastAPI app
that includes this router directly.

Contract (matches API_CONTRACT.md §Track B, with adjusted prefix /api/cv):
  Request:  multipart  session_id, plan_image (File), scale_m_per_px (float, optional)
  Response: { artifact: Artifact, rooms_detected: int, walls_detected: bool }
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, File, Form, HTTPException, UploadFile

# ── Ensure APP/backend is on sys.path so store/app_config are importable ─────
_BACKEND = Path(__file__).resolve().parents[1]
if str(_BACKEND) not in sys.path:
    sys.path.insert(0, str(_BACKEND))

import store
from cv.plan_to_3d import confidence, extrude_to_3d, export_glb, vectorize_plan

router = APIRouter(prefix="/api/cv", tags=["cv"])


@router.post("/plan_image_to_3d")
async def plan_image_to_3d(
    session_id:     str           = Form(...),
    plan_image:     UploadFile    = File(...),
    scale_m_per_px: Optional[float] = Form(default=None),
):
    """Vectorize a clean schematic floor-plan PNG → extrude → store GLB artifact.

    Steps:
      1. Write the uploaded file to a temp path.
      2. vectorize_plan() — detect room polygons via classical CV.
      3. extrude_to_3d()  — extrude polygons into a trimesh.Scene.
      4. export_glb()     — serialise to GLB bytes.
      5. store.create_artifact() — persist the GLB.
      6. Return rooms_detected, walls_detected, artifact.

    Confidence / fallback:
      If confidence.score < 0.5, the response still succeeds but the artifact
      payload includes fallback_suggested=True so the caller can invoke the
      solver path instead.
    """
    # ── Validate session ───────────────────────────────────────────────────────
    sess = store.get_session(session_id)
    if sess is None:
        raise HTTPException(status_code=404, detail=f"Session '{session_id}' not found")

    # ── Write uploaded bytes to a temp file ───────────────────────────────────
    import tempfile, os
    suffix = Path(plan_image.filename or "plan.png").suffix or ".png"
    with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
        tmp.write(await plan_image.read())
        tmp_path = tmp.name

    try:
        # ── Vectorize ─────────────────────────────────────────────────────────
        vec = vectorize_plan(tmp_path)

        # Override scale if provided by caller
        scale = scale_m_per_px if scale_m_per_px is not None else vec["scale_m_per_px"]

        # ── Extrude ───────────────────────────────────────────────────────────
        scene = extrude_to_3d(vec["rooms"], scale_m_per_px=scale)

        # ── Export GLB ────────────────────────────────────────────────────────
        glb_bytes = export_glb(scene)

        # ── Confidence ────────────────────────────────────────────────────────
        conf = confidence(
            vec["rooms"],
            entry=None,
            walls_mask=vec["walls_mask"],
            image_shape=vec["image_shape"],
        )

        walls_detected = vec["n_walls_px"] > 0

        # ── Persist artifact ──────────────────────────────────────────────────
        artifact = store.create_artifact(
            session_id=session_id,
            type="model3d",
            source="generated",
            step="plan_image_to_3d",
            blob_bytes=glb_bytes,
            ext="glb",
            mime="model/gltf-binary",
            payload={
                "rooms_detected":   vec["n_rooms"],
                "walls_detected":   walls_detected,
                "scale_m_per_px":   scale,
                "confidence":       round(conf["score"], 3),
                "fallback_suggested": conf["fallback_suggested"],
                "warnings":         vec["warnings"],
            },
        )

    finally:
        os.unlink(tmp_path)

    return {
        "artifact":       store.artifact_to_dict(artifact),
        "rooms_detected": vec["n_rooms"],
        "walls_detected": walls_detected,
    }
