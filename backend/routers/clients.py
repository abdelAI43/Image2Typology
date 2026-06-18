"""Integration — External client endpoints (Gemini Nano Banana Pro + Hunyuan).

Exposes Track C's client functions (clients/gemini.py, clients/hunyuan.py) as
HTTP endpoints under /api/clients. Each endpoint persists its result as an
artifact via store.py and returns the artifact dict the frontend expects.

All typology knowledge comes from the graph JSON (entry_dict) — no per-typology
rules live here. Every external call degrades gracefully (DEMO_MODE / cached
fallback) inside the Track C client functions, so these routes never hard-block.
"""

from __future__ import annotations

from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Body, HTTPException

import app_config
import store
from clients import gemini, hunyuan

router = APIRouter(prefix="/api/clients", tags=["clients"])


# ── helpers ──────────────────────────────────────────────────────────────────

def _artifact_dict(art) -> dict:
    """Convert a SQLModel Artifact to the plain dict the frontend's Artifact type expects."""
    return {
        "id":           art.id,
        "session_id":   art.session_id,
        "type":         art.type,
        "parent_id":    art.parent_id,
        "branch_label": art.branch_label,
        "step":         art.step,
        "source":       art.source,
        "payload_json": art.payload_json,
        "file_path":    art.file_path,
        "file_hash":    art.file_hash,
        "mime":         art.mime,
        "created_at":   art.created_at.isoformat() if art.created_at else None,
    }


def _require_session(session_id: str) -> None:
    if store.get_session(session_id) is None:
        raise HTTPException(status_code=404, detail=f"Session {session_id!r} not found")


def _require_artifact(artifact_id: str):
    art = store.get_artifact(artifact_id)
    if art is None:
        raise HTTPException(status_code=404, detail=f"Artifact {artifact_id!r} not found")
    return art


def _blob_bytes(art) -> Optional[bytes]:
    """Read an artifact's on-disk blob, if it has one."""
    if not art.file_path:
        return None
    p = app_config.DATA_DIR / art.file_path
    return p.read_bytes() if p.exists() else None


def _clean_typology_label(graph_id: str) -> str:
    """'haussmannian_etage_noble_v5' → 'haussmannian etage noble' (for the CAD prompt)."""
    label = (graph_id or "apartment").rsplit("_v", 1)[0]
    return label.replace("_", " ").strip() or "apartment"


# ── 1. /generate_building_image ───────────────────────────────────────────────

@router.post("/generate_building_image")
async def generate_building_image(
    session_id:   str = Body(...),
    prompt:       str = Body(...),
    aspect_ratio: str = Body("4:3"),
    provider:     str = Body("gemini"),
):
    """Text prompt → exterior building image (Gemini Nano Banana Pro)."""
    _require_session(session_id)

    png_bytes = gemini.generate_building_image(prompt, aspect_ratio=aspect_ratio)
    source = "cached" if app_config.DEMO_MODE else "generated"

    artifact = store.create_artifact(
        session_id=session_id,
        type="image",
        source=source,
        step="image",
        payload={"prompt": prompt, "aspect_ratio": aspect_ratio, "provider": provider},
        blob_bytes=png_bytes,
        ext="png",
        mime="image/png",
    )
    return {"artifact": _artifact_dict(artifact)}


# ── 2. /generate_mesh ─────────────────────────────────────────────────────────

@router.post("/generate_mesh")
async def generate_mesh(
    session_id:        str           = Body(...),
    prompt:            Optional[str] = Body(None),
    image_artifact_id: Optional[str] = Body(None),
    mode:              str           = Body("pro"),
):
    """Image or prompt → GLB mesh (Tencent Hunyuan3D; cached fallback on failure/DEMO_MODE)."""
    _require_session(session_id)

    image_path = None
    if image_artifact_id is not None:
        img_art = _require_artifact(image_artifact_id)
        if img_art.file_path:
            abs_p = app_config.DATA_DIR / img_art.file_path
            if abs_p.exists():
                image_path = str(abs_p)

    if image_path is None and not prompt:
        raise HTTPException(
            status_code=422,
            detail="Provide either prompt OR an image_artifact_id that has a stored image",
        )

    result   = hunyuan.generate_mesh_job(prompt=prompt, image_path=image_path, mode=mode)
    glb_path = result.get("glb_path")
    if not glb_path or not Path(glb_path).exists():
        raise HTTPException(
            status_code=502,
            detail=f"Mesh generation produced no file (status={result.get('status')})",
        )

    glb_bytes = Path(glb_path).read_bytes()
    artifact  = store.create_artifact(
        session_id=session_id,
        type="mesh",
        source=result.get("source", "generated"),
        step="mesh",
        parent_id=image_artifact_id,
        payload={"job_id": result.get("job_id"), "status": result.get("status"), "mode": mode},
        blob_bytes=glb_bytes,
        ext="glb",
        mime="model/gltf-binary",
    )
    return {
        "artifact": _artifact_dict(artifact),
        "status":   result.get("status"),
        "source":   result.get("source"),
    }


# ── 3. /render_cad ────────────────────────────────────────────────────────────

@router.post("/render_cad")
async def render_cad(
    session_id:       str = Body(...),
    plan_artifact_id: str = Body(...),
    style:            str = Body("architectural"),
    provider:         str = Body("gemini"),
):
    """Solver 2D plan (+ node graph) → realistic CAD floor-plan image (Nano Banana Pro).

    The solver plan is the source of truth: it is rendered deterministically and passed
    as the spatial seed Nano Banana *refines* (it never invents the plan). The typology
    graph is resolved from the plan artifact's parent lineage, and the whole text prompt
    is built from that graph JSON inside the Track C client.
    """
    _require_session(session_id)

    plan_art = _require_artifact(plan_artifact_id)
    if plan_art.payload_json is None or "rooms_m" not in plan_art.payload_json:
        raise HTTPException(
            status_code=422,
            detail="plan_artifact_id must reference a plan2d artifact with rooms_m",
        )

    # Walk to the graph artifact (solve_layout sets plan2d.parent_id → graph artifact)
    graph_art = store.get_artifact(plan_art.parent_id) if plan_art.parent_id else None
    if graph_art is None or graph_art.payload_json is None or "entry" not in graph_art.payload_json:
        raise HTTPException(
            status_code=422,
            detail="Could not resolve the typology graph artifact for this plan",
        )

    entry    = graph_art.payload_json["entry"]
    graph_id = graph_art.payload_json.get("graph_id", "")
    typology = _clean_typology_label(graph_id)

    rooms_m = {rid: tuple(r) for rid, r in plan_art.payload_json["rooms_m"].items()}
    fp_m    = tuple(plan_art.payload_json.get("footprint_m", [10.0, 10.0]))

    # Deterministic 2D plan PNG = the spatial seed Nano Banana refines
    from render.plan2d import render_plan
    plan_png = render_plan(rooms_m, entry, fp_m)

    node_png = _blob_bytes(graph_art)   # retrieve_graph stored the node-graph PNG here

    cad_bytes = gemini.render_cad(plan_png, node_png, typology, style, entry)
    source    = "cached" if app_config.DEMO_MODE else "generated"

    artifact = store.create_artifact(
        session_id=session_id,
        type="cad_image",
        source=source,
        step="render_cad",
        parent_id=plan_art.id,
        payload={"style": style, "typology": typology, "provider": provider},
        blob_bytes=cad_bytes,
        ext="png",
        mime="image/png",
    )
    return {"artifact": _artifact_dict(artifact)}


# ── 4. /edit_plan ─────────────────────────────────────────────────────────────

@router.post("/edit_plan")
async def edit_plan(
    session_id:      str           = Body(...),
    cad_artifact_id: str           = Body(...),
    instruction:     str           = Body(...),
    sketch_artifact_id: Optional[str] = Body(None),
    provider:        str           = Body("gemini"),
):
    """Revise a CAD plan image from a text instruction (+ optional sketch overlay)."""
    _require_session(session_id)

    cad_art   = _require_artifact(cad_artifact_id)
    cad_bytes = _blob_bytes(cad_art)
    if cad_bytes is None:
        raise HTTPException(status_code=422, detail="cad_artifact_id has no stored image")

    sketch_bytes = None
    if sketch_artifact_id is not None:
        sketch_bytes = _blob_bytes(_require_artifact(sketch_artifact_id))

    edited = gemini.edit_plan(cad_bytes, sketch_bytes, instruction)
    source = "cached" if app_config.DEMO_MODE else "generated"

    artifact = store.create_artifact(
        session_id=session_id,
        type="cad_image",
        source=source,
        step="edit_plan",
        parent_id=cad_art.id,
        payload={"instruction": instruction, "provider": provider},
        blob_bytes=edited,
        ext="png",
        mime="image/png",
    )
    return {"artifact": _artifact_dict(artifact)}
