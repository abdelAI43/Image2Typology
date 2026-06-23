"""Integration — External client endpoints (Gemini Nano Banana Pro + Hunyuan).

Exposes Track C's client functions (clients/gemini.py, clients/hunyuan.py) as
HTTP endpoints under /api/clients. Each endpoint persists its result as an
artifact via store.py and returns the artifact dict the frontend expects.

All typology knowledge comes from the graph JSON (entry_dict) — no per-typology
rules live here. Every external call degrades gracefully (DEMO_MODE / cached
fallback) inside the Track C client functions, so these routes never hard-block.
"""

from __future__ import annotations

import asyncio
import logging
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Body, HTTPException

import app_config
import mesh_io
import store
from clients import gemini, hunyuan

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/clients", tags=["clients"])


def _obj_to_glb_robust(path: str | Path) -> Optional[bytes]:
    """OBJ → embedded-GLB bytes, tolerating Hunyuan's malformed top-level ``.obj``.

    download_result sometimes writes the raw (ZIP) payload to ``<jobid>.obj`` *and*
    extracts the genuine textured mesh into ``<jobid>/``. If the given file won't parse,
    fall back to a sibling ``.obj`` that ships a companion ``.mtl`` (the real export) so a
    generation is never silently lost just because the top-level file is broken.
    """
    p = Path(path)
    try:
        return mesh_io.to_glb_bytes(p)
    except Exception as exc:  # malformed/unsupported — try the extracted job folder
        logger.warning("OBJ→GLB failed for %s (%s) — searching job folder", p, exc)
        for d in (p.parent, p.with_suffix("")):
            if not d.is_dir():
                continue
            for cand in sorted(d.glob("*.obj")):
                if list(cand.parent.glob("*.mtl")):
                    try:
                        return mesh_io.to_glb_bytes(cand)
                    except Exception:
                        continue
        return None


# ── helpers ──────────────────────────────────────────────────────────────────

def _artifact_dict(art) -> dict:
    """Serialize an Artifact (single source of truth lives in store.artifact_to_dict)."""
    return store.artifact_to_dict(art)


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


def _latest_in_session(session_id: str, art_type: str):
    arts = [a for a in store.list_artifacts(session_id) if a.type == art_type]
    return arts[-1] if arts else None


def _building_description(session_id: str) -> Optional[str]:
    """Earliest image artifact's prompt = the user's building description (CAD style hint)."""
    for a in store.list_artifacts(session_id):
        if a.type == "image" and a.payload_json and a.payload_json.get("prompt"):
            return a.payload_json["prompt"]
    return None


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

    # Offload the blocking SDK call so the event loop stays free (other requests
    # like rename / list-sessions must not block while an image is rendering).
    png_bytes = await asyncio.to_thread(gemini.generate_building_image, prompt, aspect_ratio)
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

    # Hunyuan often returns OBJ (inside a ZIP) even when GLB is requested. Generate
    # AND normalise to real GLB in one worker thread so (a) the long poll never blocks
    # the event loop and (b) the viewer's glTF loader gets genuine GLB bytes — storing
    # OBJ bytes under a .glb name was why the mesh silently failed to appear.
    def _generate_and_normalize():
        res = hunyuan.generate_mesh_job(prompt=prompt, image_path=image_path, mode=mode)
        gp = res.get("glb_path")
        if not gp or not Path(gp).exists():
            return res, None
        # Hunyuan Pro returns OBJ (+ .mtl + texture in the same folder); trimesh converts
        # that to GLB WITH the texture embedded. If a real GLB ever comes back (e.g. Rapid
        # mode, or the cached fallback), keep it raw to preserve embedded textures.
        if str(gp).lower().endswith(".glb"):
            return res, Path(gp).read_bytes()   # already a GLB (Rapid / cached) — keep raw
        glb = _obj_to_glb_robust(gp)            # tolerates a malformed top-level OBJ
        if glb is None:
            return res, None
        # Save a ready-to-upload textured GLB inside the Hunyuan job folder, so the mesh
        # can also be re-uploaded manually with its texture intact (a bare .obj upload
        # loses it). Only for OBJ conversions — never for the .glb passthrough above.
        try:
            folder = Path(gp).parent
            (folder / f"{folder.name}.glb").write_bytes(glb)
        except Exception:
            pass
        return res, glb

    result, glb_bytes = await asyncio.to_thread(_generate_and_normalize)
    if glb_bytes is None:
        raise HTTPException(
            status_code=502,
            detail=f"Mesh generation produced no file (status={result.get('status')})",
        )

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

    fp_m    = tuple(plan_art.payload_json.get("footprint_m", [10.0, 10.0]))

    # NEW approach: give Nano Banana the footprint OUTLINE (the exact canvas) + the
    # topology graph + the user's building description, and let it resolve the layout —
    # instead of forcing it to trace the rule-based solver plan (which leaves dead space
    # on irregular footprints). The topology graph stays the source of truth.
    fp_art      = _latest_in_session(session_id, "footprint")
    polygon_wkt = fp_art.payload_json.get("polygon_wkt") if (fp_art and fp_art.payload_json) else None
    style_desc  = _building_description(session_id)
    node_png    = _blob_bytes(graph_art)   # retrieve_graph stored the node-graph PNG here

    def _render():
        from render.plan2d import render_outline
        outline_png = render_outline(footprint_m=fp_m, polygon_wkt=polygon_wkt)
        return gemini.render_cad(outline_png, node_png, typology, style, entry,
                                 style_description=style_desc)

    cad_bytes = await asyncio.to_thread(_render)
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

    edited = await asyncio.to_thread(gemini.edit_plan, cad_bytes, sketch_bytes, instruction)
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
