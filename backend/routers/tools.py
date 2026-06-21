"""Track A — Pipeline tool endpoints.

Endpoints (all under /api/tools):
  POST /extract_footprint     — dims or mesh → footprint artifact
  POST /classify_typology     — image upload → typology label + scores artifact
  POST /retrieve_graph        — typology + envelope → best-fit graph artifact
  POST /solve_layout          — graph + footprint → room-rect plan artifact
  POST /render_plan_2d        — plan + graph → labeled PNG image artifact
  POST /build_3d_from_solver  — plan + graph → .glb model3d artifact
"""

from __future__ import annotations

import asyncio
import io
import json
import os
import tempfile
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Body, File, Form, HTTPException, UploadFile
from fastapi.responses import JSONResponse
from PIL import Image

import app_config
import mesh_io
import store
from pipeline_bridge import (
    # footprint
    footprint_from_dims, footprint_from_mesh, rescale_to_area,
    # rag
    load_corpus, single_floor, retrieve, explain_choice, template_explanation,
    # solver
    solve,
    # builder3d
    node_meta_from_entry, build_geometry, door_segments, door_geometry,
    # classify
    classify_typology,
    # plot
    plot_entry,
)

router = APIRouter(prefix="/api/tools", tags=["tools"])


# ── helpers ──────────────────────────────────────────────────────────────────

def _artifact_dict(art) -> dict:
    """Serialize an Artifact (single source of truth lives in store.artifact_to_dict)."""
    return store.artifact_to_dict(art)


def _require_session(session_id: str) -> None:
    """Raise 404 if the session doesn't exist."""
    sess = store.get_session(session_id)
    if sess is None:
        raise HTTPException(status_code=404, detail=f"Session {session_id!r} not found")


def _require_artifact(artifact_id: str) -> object:
    """Return the artifact or raise 404."""
    art = store.get_artifact(artifact_id)
    if art is None:
        raise HTTPException(status_code=404, detail=f"Artifact {artifact_id!r} not found")
    return art


# ── 1. /extract_footprint ─────────────────────────────────────────────────────

class ExtractFootprintRequest:
    pass  # handled via Form/Body below


@router.post("/extract_footprint")
async def extract_footprint(
    session_id:       str           = Body(...),
    mesh_artifact_id: Optional[str] = Body(None),
    width_m:          Optional[float] = Body(None),
    depth_m:          Optional[float] = Body(None),
    area_m2:          Optional[float] = Body(None),
):
    """Extract a footprint from dimensions or from an already-uploaded mesh artifact."""
    _require_session(session_id)

    if mesh_artifact_id is not None:
        art = _require_artifact(mesh_artifact_id)
        if art.file_path is None:
            raise HTTPException(status_code=422, detail="Mesh artifact has no file_path")
        mesh_abs = app_config.DATA_DIR / art.file_path
        if not mesh_abs.exists():
            raise HTTPException(status_code=422, detail=f"Mesh file not found: {mesh_abs}")
        fp = footprint_from_mesh(str(mesh_abs))
        source_label = "mesh"
    elif width_m is not None and depth_m is not None:
        fp = footprint_from_dims(float(width_m), float(depth_m))
        source_label = "dims"
    else:
        raise HTTPException(
            status_code=422,
            detail="Provide either mesh_artifact_id OR both width_m and depth_m",
        )

    # Optional area rescale
    if area_m2 is not None:
        fp = rescale_to_area(fp, float(area_m2))

    # Serialise the polygon to WKT (the Shapely polygon is not JSON-serializable)
    poly = fp["polygon"]
    poly_wkt = poly.wkt if poly is not None else None

    payload = {
        "area_m2":      fp["area_m2"],
        "aspect_ratio": fp["aspect_ratio"],
        "shape":        fp["shape"],
        "bbox":         list(fp["bbox"]),
        "source":       fp["source"],
        "polygon_wkt":  poly_wkt,
    }

    artifact = store.create_artifact(
        session_id=session_id,
        type="footprint",
        source="generated",
        step="footprint",
        payload=payload,
    )

    return {
        "artifact": _artifact_dict(artifact),
        "footprint": {
            "area_m2":      fp["area_m2"],
            "aspect_ratio": fp["aspect_ratio"],
            "shape":        fp["shape"],
            "bbox":         list(fp["bbox"]),
            "source":       source_label,
        },
    }


# ── 2. /classify_typology ─────────────────────────────────────────────────────

@router.post("/classify_typology")
async def classify_typology_endpoint(
    session_id: str        = Form(...),
    image:      UploadFile = File(...),
):
    """Classify a building image using CLIP and store both image + typology artifacts."""
    _require_session(session_id)

    img_bytes = await image.read()
    pil_img   = Image.open(io.BytesIO(img_bytes)).convert("RGB")

    # Store the uploaded image as an artifact
    ext  = Path(image.filename or "image.jpg").suffix.lstrip(".") or "jpg"
    mime = image.content_type or f"image/{ext}"
    img_artifact = store.create_artifact(
        session_id=session_id,
        type="image",
        source="uploaded",
        step="classify",
        blob_bytes=img_bytes,
        ext=ext,
        mime=mime,
    )

    # Run CLIP classification
    result = classify_typology(pil_img)

    typology_artifact = store.create_artifact(
        session_id=session_id,
        type="typology",
        source="generated",
        step="classify",
        parent_id=img_artifact.id,
        payload={
            "typology":          result["typology"],
            "confidence":        result["confidence"],
            "normalized_scores": result.get("normalized_scores", {}),
            "raw_scores":        result.get("raw_scores", {}),
            "best_prompt":       result.get("best_prompt", ""),
        },
    )

    # Attach chat messages so the uploaded image + typology cards render (and persist
    # on reload). Without this, an uploaded image leaves no visible trace in the chat.
    store.add_message(
        session_id, "tool", f"Uploaded image: {image.filename or 'image'}",
        tool_name="upload_image", artifact_id=img_artifact.id,
    )
    store.add_message(
        session_id, "tool",
        f"classify_typology → {result['typology']} (similarity {result['confidence']:.2f})",
        tool_name="classify_typology", artifact_id=typology_artifact.id,
    )
    store.add_message(
        session_id, "assistant",
        f"We think the typology that would best fit this building is **{result['typology']}** "
        f"(CLIP similarity {round(result['confidence'] * 100)}%). The typology you choose drives the "
        f"floor-plan arrangement — it isn't a claim about what the building actually is. "
        f"Keep it, or switch (e.g. say \"use existenzminimum\").",
    )

    return {
        "artifact":          _artifact_dict(typology_artifact),
        "typology":          result["typology"],
        "confidence":        result["confidence"],
        "normalized_scores": result.get("normalized_scores", {}),
    }


# ── 2b. /upload_mesh — user-provided 3D mesh → mesh artifact ──────────────────

@router.post("/upload_mesh")
async def upload_mesh(
    session_id: str        = Form(...),
    mesh:       UploadFile = File(...),
):
    """Accept a user-uploaded mesh (GLB/OBJ/STL/FBX/PLY/glTF) and store it as a
    ``mesh`` artifact, normalised to self-contained GLB so the viewer + Floor Editor
    can load it. Lets a session start from (or inject) an existing mesh."""
    _require_session(session_id)

    raw = await mesh.read()
    if not raw:
        raise HTTPException(status_code=422, detail="Empty mesh upload")

    suffix = (Path(mesh.filename or "mesh.glb").suffix or ".glb").lower()
    if suffix == ".glb":
        # Already viewer-ready and self-contained — store raw so EMBEDDED TEXTURES
        # survive. (A trimesh re-export silently drops glTF textures, which is why an
        # uploaded mesh came in untextured while the raw-copied library mesh kept its.)
        glb_bytes = raw
    else:
        # OBJ/STL/FBX/PLY/glTF → normalise to GLB via trimesh (geometry only; a single
        # uploaded OBJ does not carry its separate .mtl/texture files).
        with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as tf:
            tf.write(raw)
            tmp = tf.name
        try:
            glb_bytes = await asyncio.to_thread(mesh_io.to_glb_bytes, tmp)
        except Exception as exc:
            raise HTTPException(status_code=422, detail=f"Could not read mesh file: {exc}")
        finally:
            try:
                os.unlink(tmp)
            except OSError:
                pass

    artifact = store.create_artifact(
        session_id=session_id,
        type="mesh",
        source="uploaded",
        step="mesh",
        blob_bytes=glb_bytes,
        ext="glb",
        mime="model/gltf-binary",
        payload={"filename": mesh.filename, "uploaded": True},
    )
    # Attach a chat message so the mesh card (with the Floor Editor button) renders
    # and survives reload — without this the upload is invisible in the transcript.
    store.add_message(
        session_id, "tool", f"Uploaded mesh: {mesh.filename or 'mesh'}",
        tool_name="upload_mesh", artifact_id=artifact.id,
    )
    return {"artifact": _artifact_dict(artifact)}


# ── 3. /retrieve_graph ────────────────────────────────────────────────────────

@router.post("/retrieve_graph")
async def retrieve_graph(
    session_id:   str           = Body(...),
    typology:     str           = Body(...),
    area_m2:      float         = Body(...),
    bed_count:    Optional[float]= Body(None),
    aspect_ratio: Optional[float]= Body(None),
    shape:        Optional[str] = Body(None),
    k:            int            = Body(3),
    exclude:      Optional[list] = Body(None),
    graph_id:     Optional[str]  = Body(None),
):
    """Retrieve the best-fitting typology graphs from the curated corpus.

    ``graph_id`` forces a specific graph; otherwise ``exclude`` (graph_ids already
    tried this session) lets 'regenerate' cycle to the next-best variant.
    """
    _require_session(session_id)

    corpus  = single_floor(load_corpus())
    # Wider candidate set so exclusion/selection has alternatives to choose from.
    results = retrieve(corpus, typology, area_m2,
                       bed_count=bed_count, aspect_ratio=aspect_ratio,
                       shape=shape, k=max(k, 8))

    if not results:
        raise HTTPException(
            status_code=404,
            detail=f"No single_floor {typology!r} graphs in corpus "
                   f"(area={area_m2}, beds={bed_count})",
        )

    # Choose: explicit graph_id wins → else best not in `exclude` → else top match.
    top = None
    if graph_id:
        top = next((r for r in results if r["graph_id"] == graph_id), None)
    if top is None and exclude:
        ex = set(exclude)
        top = next((r for r in results if r["graph_id"] not in ex), None)
    if top is None:
        top = results[0]
    entry  = top["entry"]
    runner = next((r for r in results if r["graph_id"] != top["graph_id"]), None)

    # Explanation (template, no LLM)
    query_dict = {
        "typology":     typology,
        "area_m2":      area_m2,
        "bed_count":    bed_count,
        "aspect_ratio": aspect_ratio,
        "shape":        shape,
    }
    explanation = explain_choice(query_dict, top, runner_up=runner, use_llm=False)

    # Render the top entry's node graph PNG
    sess_dir = app_config.DATA_DIR / "sessions" / session_id
    sess_dir.mkdir(parents=True, exist_ok=True)

    import uuid as _uuid
    png_name = f"{_uuid.uuid4().hex}.png"
    png_path = sess_dir / png_name

    try:
        plot_entry(entry, str(png_path))
    except Exception as _e:
        # Non-fatal: graph PNG is decorative; store artifact without file
        import warnings
        warnings.warn(f"plot_entry failed: {_e}")
        png_path = None

    # The graph artifact payload holds the chosen entry dict + score/detail
    payload = {
        "entry":       entry,
        "score":       top["score"],
        "detail":      top["detail"],
        "graph_id":    top["graph_id"],
        "explanation": explanation,
    }

    rel_file = f"sessions/{session_id}/{png_name}" if png_path and png_path.exists() else None
    graph_artifact = store.create_artifact(
        session_id=session_id,
        type="graph",
        source="generated",
        step="retrieve",
        payload=payload,
        blob_bytes=png_path.read_bytes() if (png_path and png_path.exists()) else None,
        ext="png",
        mime="image/png",
    )

    # Build the results list for the response
    results_out = []
    for r in results:
        q2 = dict(query_dict)
        exp_r = explain_choice(q2, r, use_llm=False)
        results_out.append({
            "graph_id":   r["graph_id"],
            "score":      r["score"],
            "detail":     r["detail"],
            "explanation": exp_r,
        })

    return {
        "artifact": _artifact_dict(graph_artifact),
        "results":  results_out,
    }


# ── 4. /solve_layout ─────────────────────────────────────────────────────────

@router.post("/solve_layout")
async def solve_layout(
    session_id:          str = Body(...),
    graph_artifact_id:   str = Body(...),
    footprint_artifact_id: str = Body(...),
    n_max:               int = Body(20000),
    seed:                int = Body(42),
):
    """Solve the room layout: graph + footprint → room rectangles."""
    _require_session(session_id)

    g_art = _require_artifact(graph_artifact_id)
    f_art = _require_artifact(footprint_artifact_id)

    if g_art.payload_json is None:
        raise HTTPException(status_code=422, detail="Graph artifact has no payload_json")
    if f_art.payload_json is None:
        raise HTTPException(status_code=422, detail="Footprint artifact has no payload_json")

    entry = g_art.payload_json.get("entry")
    if entry is None:
        raise HTTPException(status_code=422, detail="Graph artifact payload missing 'entry'")

    fp_payload = f_art.payload_json
    # Reconstruct the Shapely polygon from WKT if present
    footprint_arg = None
    if "polygon_wkt" in fp_payload and fp_payload["polygon_wkt"]:
        try:
            from shapely import wkt as _wkt
            poly = _wkt.loads(fp_payload["polygon_wkt"])
            # If it's a MultiPolygon, take the largest part
            if hasattr(poly, "geoms"):
                poly = max(poly.geoms, key=lambda g: g.area)
            bbox = fp_payload.get("bbox")
            if bbox:
                W = float(bbox[2] - bbox[0])
                D = float(bbox[3] - bbox[1])
                footprint_arg = (W, D)
            else:
                minx, miny, maxx, maxy = poly.bounds
                footprint_arg = (maxx - minx, maxy - miny)
        except Exception:
            pass

    if footprint_arg is None:
        bbox = fp_payload.get("bbox")
        if bbox:
            footprint_arg = (float(bbox[2] - bbox[0]), float(bbox[3] - bbox[1]))
        else:
            raise HTTPException(status_code=422, detail="Footprint artifact has no usable bbox")

    sol = solve(entry, footprint=footprint_arg, n_max=n_max, seed=seed)

    # rooms_m: {id: (x0, y0, w, l)}
    # Serialize to JSON-safe form (tuples → lists)
    rooms_m_out = {rid: list(rect) for rid, rect in sol["rooms_m"].items()}
    fp_m        = list(sol["footprint_m"])
    report      = sol.get("report", {})

    # Clean up report for JSON (may contain tuples from missing_required etc.)
    def _clean(v):
        if isinstance(v, tuple):
            return list(v)
        if isinstance(v, list):
            return [_clean(x) for x in v]
        if isinstance(v, dict):
            return {k2: _clean(v2) for k2, v2 in v.items()}
        return v

    report_clean = _clean(report)

    payload = {
        "rooms_m":     rooms_m_out,
        "footprint_m": fp_m,
        "ok":          sol.get("ok", False),
        "mode":        sol.get("mode", "unknown"),
        "report":      report_clean,
        "iterations":  sol.get("iterations", 0),
    }

    artifact = store.create_artifact(
        session_id=session_id,
        type="plan2d",
        source="generated",
        step="solve",
        parent_id=g_art.id,
        payload=payload,
    )

    return {
        "artifact":    _artifact_dict(artifact),
        "rooms_m":     rooms_m_out,
        "footprint_m": fp_m,
        "ok":          sol.get("ok", False),
        "mode":        sol.get("mode", "unknown"),
        "report":      report_clean,
    }


# ── 5. /render_plan_2d ────────────────────────────────────────────────────────

@router.post("/render_plan_2d")
async def render_plan_2d(
    session_id:        str = Body(...),
    plan_artifact_id:  str = Body(...),
    graph_artifact_id: str = Body(...),
    dpi:               int = Body(160),
):
    """Render a labeled 2D floor plan PNG from the solver output."""
    _require_session(session_id)

    plan_art  = _require_artifact(plan_artifact_id)
    graph_art = _require_artifact(graph_artifact_id)

    if plan_art.payload_json is None:
        raise HTTPException(status_code=422, detail="Plan artifact has no payload_json")
    if graph_art.payload_json is None:
        raise HTTPException(status_code=422, detail="Graph artifact has no payload_json")

    rooms_m   = plan_art.payload_json.get("rooms_m", {})
    fp_m      = plan_art.payload_json.get("footprint_m", [10.0, 10.0])
    entry     = graph_art.payload_json.get("entry", {})

    # Convert rooms_m lists back to tuples expected by downstream functions
    rooms_m_t = {rid: tuple(rect) for rid, rect in rooms_m.items()}
    fp_m_t    = tuple(fp_m)

    # Render
    from render.plan2d import render_plan
    png_bytes = render_plan(rooms_m_t, entry, fp_m_t, dpi=dpi)

    artifact = store.create_artifact(
        session_id=session_id,
        type="image",
        source="generated",
        step="render",
        parent_id=plan_art.id,
        blob_bytes=png_bytes,
        ext="png",
        mime="image/png",
    )

    return {"artifact": _artifact_dict(artifact)}


# ── 6. /build_3d_from_solver ─────────────────────────────────────────────────

@router.post("/build_3d_from_solver")
async def build_3d_from_solver(
    session_id:        str   = Body(...),
    plan_artifact_id:  str   = Body(...),
    graph_artifact_id: str   = Body(...),
    floor_height_m:    float = Body(2.7),
):
    """Build a 3D GLB from the solver output using room prisms."""
    _require_session(session_id)

    plan_art  = _require_artifact(plan_artifact_id)
    graph_art = _require_artifact(graph_artifact_id)

    if plan_art.payload_json is None:
        raise HTTPException(status_code=422, detail="Plan artifact has no payload_json")
    if graph_art.payload_json is None:
        raise HTTPException(status_code=422, detail="Graph artifact has no payload_json")

    rooms_m = plan_art.payload_json.get("rooms_m", {})
    fp_m    = plan_art.payload_json.get("footprint_m", [10.0, 10.0])
    entry   = graph_art.payload_json.get("entry", {})

    rooms_m_t = {rid: tuple(rect) for rid, rect in rooms_m.items()}
    fp_m_t    = tuple(fp_m) if isinstance(fp_m, list) else fp_m

    meta = node_meta_from_entry(entry)

    # Build TopologicPy geometry + get door info
    try:
        topology, kind = build_geometry(rooms_m_t, meta, floor_height=floor_height_m)
        doors = door_segments(rooms_m_t, entry, footprint_m=fp_m_t)
        door_count = sum(1 for d in doors if d.get("fits", False))
    except Exception as _topo_err:
        # Fall back to trimesh room-prism GLB
        kind = "cluster"
        topology = None
        doors = []
        door_count = 0

    # Export to GLB via trimesh (room prism path — works even if topologicpy fails)
    glb_bytes, cell_count = _export_glb_trimesh(rooms_m_t, meta, floor_height_m)

    artifact = store.create_artifact(
        session_id=session_id,
        type="model3d",
        source="generated",
        step="build3d",
        parent_id=plan_art.id,
        blob_bytes=glb_bytes,
        ext="glb",
        mime="model/gltf-binary",
        payload={
            "cell_count": cell_count,
            "door_count": door_count,
            "kind":       kind,
        },
    )

    return {
        "artifact":   _artifact_dict(artifact),
        "cell_count": cell_count,
        "door_count": door_count,
        "kind":       kind,
    }


# ── 7. /export_3dm ────────────────────────────────────────────────────────────

@router.post("/export_3dm")
async def export_3dm(
    session_id:        str = Body(...),
    plan_artifact_id:  str = Body(...),
    graph_artifact_id: str = Body(...),
):
    """Export the solved layout to a Rhino .3dm (one layer-named Brep box per room)."""
    _require_session(session_id)
    plan_art  = _require_artifact(plan_artifact_id)
    graph_art = _require_artifact(graph_artifact_id)
    if plan_art.payload_json is None or "rooms_m" not in plan_art.payload_json:
        raise HTTPException(status_code=422, detail="plan_artifact_id must reference a plan2d artifact")
    if graph_art.payload_json is None or "entry" not in graph_art.payload_json:
        raise HTTPException(status_code=422, detail="graph_artifact_id must reference a graph artifact")

    rooms_m = {rid: tuple(rect) for rid, rect in plan_art.payload_json["rooms_m"].items()}
    entry   = graph_art.payload_json["entry"]
    meta    = node_meta_from_entry(entry)

    import export3dm
    dm_bytes = export3dm.rooms_to_3dm_bytes(rooms_m, meta)

    artifact = store.create_artifact(
        session_id=session_id,
        type="model3d",
        source="generated",
        step="export_3dm",
        parent_id=plan_art.id,
        blob_bytes=dm_bytes,
        ext="3dm",
        mime="model/vnd.opennurbs.3dm",
        payload={"format": "3dm", "room_count": len(rooms_m)},
    )
    return {"artifact": _artifact_dict(artifact), "room_count": len(rooms_m)}


# ── 8. /slice_mesh — Floor Editor: preview all floors ─────────────────────────

@router.post("/slice_mesh")
async def slice_mesh(
    session_id:       str            = Body(...),
    mesh_artifact_id: str            = Body(...),
    target_height_m:  float          = Body(10.0),
    levels:           Optional[list] = Body(None),
):
    """Slice a mesh into floors for the interactive Floor Editor.

    Scales the mesh to target_height_m, then either slices at the explicit `levels`
    (user-positioned cut planes) or auto-detects floors. Returns each floor's outline
    + height + centroid for the UI to preview; creates NO artifact (the user picks one
    via /select_floor).
    """
    _require_session(session_id)
    art = _require_artifact(mesh_artifact_id)
    if not art.file_path:
        raise HTTPException(status_code=422, detail="Mesh artifact has no file_path")
    mesh_abs = app_config.DATA_DIR / art.file_path
    if not mesh_abs.exists():
        raise HTTPException(status_code=422, detail=f"Mesh file not found: {mesh_abs}")

    from pipeline_bridge import floors_from_mesh
    floors = floors_from_mesh(str(mesh_abs), target_height=float(target_height_m), levels=levels)

    out = []
    for fl in floors:
        poly = fl.get("polygon")
        out.append({
            "index":          fl["index"],
            "z_m":            fl["z"],
            "floor_height_m": fl["floor_height"],
            "area_m2":        fl["area_m2"],
            "aspect_ratio":   fl["aspect_ratio"],
            "shape":          fl["shape"],
            "bbox":           list(fl["bbox"]),
            "centroid":       fl["centroid"],
            "polygon_wkt":    poly.wkt if poly is not None else None,
        })
    return {"floors": out, "scaled_height_m": float(target_height_m), "n_floors": len(out)}


# ── 9. /select_floor — Floor Editor: chosen floor → footprint artifact ────────

@router.post("/select_floor")
async def select_floor(
    session_id:       str            = Body(...),
    mesh_artifact_id: str            = Body(...),
    polygon_wkt:      str            = Body(...),
    area_m2:          float          = Body(...),
    aspect_ratio:     float          = Body(...),
    shape:            str            = Body(...),
    floor_config:     Optional[dict] = Body(None),
):
    """Turn the floor outline the user chose in the editor into the footprint artifact.

    Produces the same artifact shape as /extract_footprint, so retrieve/solve are
    unchanged downstream. The full floor configuration is stored for provenance.
    """
    _require_session(session_id)
    mesh_art = _require_artifact(mesh_artifact_id)

    from shapely import wkt as _wkt
    try:
        poly = _wkt.loads(polygon_wkt)
    except Exception:
        raise HTTPException(status_code=422, detail="Invalid polygon_wkt")
    if hasattr(poly, "geoms"):
        poly = max(poly.geoms, key=lambda g: g.area)
    minx, miny, maxx, maxy = poly.bounds

    payload = {
        "area_m2":      float(area_m2),
        "aspect_ratio": float(aspect_ratio),
        "shape":        shape,
        "bbox":         [round(minx, 2), round(miny, 2), round(maxx, 2), round(maxy, 2)],
        "source":       "mesh+floor_editor",
        "polygon_wkt":  poly.wkt,
        "floor_config": floor_config or {},
    }
    artifact = store.create_artifact(
        session_id=session_id, type="footprint", source="generated", step="footprint",
        parent_id=mesh_art.id, payload=payload,
    )
    return {
        "artifact":  _artifact_dict(artifact),
        "footprint": {"area_m2": float(area_m2), "aspect_ratio": float(aspect_ratio),
                      "shape": shape, "source": "mesh+floor_editor"},
    }


def _export_glb_trimesh(rooms_m: dict[str, tuple], meta: dict[str, dict],
                         floor_height: float) -> tuple[bytes, int]:
    """Export room prisms as a GLB using trimesh. Returns (bytes, room_count)."""
    import trimesh
    import numpy as np

    scene = trimesh.Scene()
    for rid, (x0, y0, w, l) in rooms_m.items():
        if w <= 1e-6 or l <= 1e-6:
            continue
        box = trimesh.creation.box(extents=[w, l, floor_height])
        # Centre the box, then translate to the room's lower-left position
        box.apply_translation([x0 + w / 2, y0 + l / 2, floor_height / 2])

        # Apply a face color from the meta dict
        m = meta.get(rid, {})
        hex_color = m.get("color", "#CCCCCC").lstrip("#")
        try:
            r, g, b = int(hex_color[0:2], 16), int(hex_color[2:4], 16), int(hex_color[4:6], 16)
        except (ValueError, IndexError):
            r, g, b = 204, 204, 204
        # Opaque rooms (alpha 255) so the frontend edge overlay reads clearly on the
        # dark viewer background (translucent pastel blocks were hard to tell apart).
        box.visual.face_colors = np.array([[r, g, b, 255]] * len(box.faces), dtype=np.uint8)

        scene.add_geometry(box, node_name=rid)

    # Convert Z-up (our pipeline convention) to Y-up (glTF / three.js) so the floor
    # plan lies flat on the ground in the viewer instead of standing upright.
    scene.apply_transform(trimesh.transformations.rotation_matrix(-np.pi / 2.0, [1, 0, 0]))

    # Export to GLB bytes
    with tempfile.NamedTemporaryFile(suffix=".glb", delete=False) as tf:
        tmp = tf.name
    try:
        scene.export(tmp, file_type="glb")
        glb_bytes = Path(tmp).read_bytes()
    finally:
        try:
            os.unlink(tmp)
        except OSError:
            pass

    return glb_bytes, len(rooms_m)
