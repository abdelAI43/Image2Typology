"""Forking — branch an artifact into a labeled alternative, keeping the original.

A fork re-runs the artifact's producing step with variation and tags the result with
a ``branch_label`` (the ArtifactCard renders that chip). The new artifact becomes the
latest of its type, so the chat's subsequent steps build on the chosen branch while
every earlier alternative stays in the transcript — letting the user explore variants
without losing past ones.

Supported fork points (where alternatives are meaningful):
  - plan2d    → re-solve the layout with a fresh seed (a different room arrangement)
  - cad_image → re-render the CAD image (or apply an edit instruction)
"""

from __future__ import annotations

import hashlib
import random
from typing import Optional

from fastapi import APIRouter, Body, HTTPException

import app_config
import store
from store import artifact_to_dict

router = APIRouter(prefix="/api/fork", tags=["fork"])


def _seed_from_label(label: str, base: int = 42) -> int:
    """Deterministic-ish seed from a branch label (so re-forking the same label repeats)."""
    if not label:
        return random.randint(1, 1_000_000)
    return base + (int(hashlib.sha256(label.encode("utf-8")).hexdigest(), 16) % 90_000) + 1


def _json_safe(v):
    if isinstance(v, tuple):
        return list(v)
    if isinstance(v, list):
        return [_json_safe(x) for x in v]
    if isinstance(v, dict):
        return {k: _json_safe(x) for k, x in v.items()}
    return v


@router.post("")
async def fork(
    session_id:         str           = Body(...),
    parent_artifact_id: str           = Body(...),
    branch_label:       str           = Body("variant"),
    instruction:        Optional[str] = Body(None),
):
    """Create a labeled alternative of an artifact, keeping the original."""
    if store.get_session(session_id) is None:
        raise HTTPException(status_code=404, detail=f"Session {session_id!r} not found")
    art = store.get_artifact(parent_artifact_id)
    if art is None:
        raise HTTPException(status_code=404, detail=f"Artifact {parent_artifact_id!r} not found")

    if art.type == "plan2d":
        return _fork_plan2d(session_id, art, branch_label)
    if art.type == "cad_image":
        return _fork_cad(session_id, art, branch_label, instruction)

    raise HTTPException(
        status_code=422,
        detail=(f"Forking creates variants of a layout (plan2d) or CAD (cad_image), not "
                f"{art.type!r}. To use a different 3D mesh, drag-and-drop or upload a mesh "
                f"file in the chat — it goes through the Floor Editor to set the footprint."),
    )


def _fork_plan2d(session_id: str, plan_art, branch_label: str) -> dict:
    from pipeline_bridge import solve

    if plan_art.payload_json is None or plan_art.parent_id is None:
        raise HTTPException(status_code=422, detail="plan2d artifact missing payload or graph link")
    graph_art = store.get_artifact(plan_art.parent_id)
    if graph_art is None or not graph_art.payload_json or "entry" not in graph_art.payload_json:
        raise HTTPException(status_code=422, detail="Could not resolve the graph for this plan")

    entry = graph_art.payload_json["entry"]
    fp_m  = plan_art.payload_json.get("footprint_m", [10.0, 10.0])
    seed  = _seed_from_label(branch_label)
    sol   = solve(entry, footprint=tuple(fp_m), seed=seed)

    new = store.create_artifact(
        session_id=session_id, type="plan2d", source="generated", step="solve",
        parent_id=graph_art.id, branch_label=branch_label,
        payload={
            "rooms_m":     {rid: list(r) for rid, r in sol["rooms_m"].items()},
            "footprint_m": list(sol["footprint_m"]),
            "ok":          sol.get("ok", False),
            "mode":        sol.get("mode", "unknown"),
            "report":      _json_safe(sol.get("report", {})),
            "seed":        seed,
        },
    )
    siblings = [artifact_to_dict(a) for a in store.get_children(graph_art.id) if a.type == "plan2d"]
    return {"artifact": artifact_to_dict(new), "fork_tree": siblings}


def _fork_cad(session_id: str, cad_art, branch_label: str, instruction: Optional[str]) -> dict:
    from clients import gemini
    from render.plan2d import render_plan

    plan_art = store.get_artifact(cad_art.parent_id) if cad_art.parent_id else None
    if plan_art is None or not plan_art.payload_json or "rooms_m" not in plan_art.payload_json:
        raise HTTPException(status_code=422, detail="Could not resolve the plan for this CAD image")
    graph_art = store.get_artifact(plan_art.parent_id) if plan_art.parent_id else None
    entry = graph_art.payload_json["entry"] if (graph_art and graph_art.payload_json) else {}

    rooms_m = {rid: tuple(r) for rid, r in plan_art.payload_json["rooms_m"].items()}
    fp_m    = tuple(plan_art.payload_json.get("footprint_m", [10.0, 10.0]))
    plan_png = render_plan(rooms_m, entry, fp_m)

    node_png = None
    if graph_art and graph_art.file_path:
        p = app_config.DATA_DIR / graph_art.file_path
        if p.exists():
            node_png = p.read_bytes()

    typology = (graph_art.payload_json.get("graph_id", "apartment")
                if (graph_art and graph_art.payload_json) else "apartment")

    if instruction:
        cad_bytes = None
        if cad_art.file_path:
            cp = app_config.DATA_DIR / cad_art.file_path
            if cp.exists():
                cad_bytes = cp.read_bytes()
        out = gemini.edit_plan(cad_bytes or plan_png, None, instruction)
    else:
        out = gemini.render_cad(plan_png, node_png, typology, "architectural", entry)

    new = store.create_artifact(
        session_id=session_id, type="cad_image",
        source=("cached" if app_config.DEMO_MODE else "generated"),
        step="render_cad", parent_id=plan_art.id, branch_label=branch_label,
        blob_bytes=out, ext="png", mime="image/png",
        payload={"branch": branch_label, "instruction": instruction},
    )
    siblings = [artifact_to_dict(a) for a in store.get_children(plan_art.id) if a.type == "cad_image"]
    return {"artifact": artifact_to_dict(new), "fork_tree": siblings}
