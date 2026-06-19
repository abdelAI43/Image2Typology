"""Integration — Chat orchestrator (DeepSeek function-calling, SSE streaming).

Two responsibilities:

1. Session / message / artifact CRUD under ``/api/chat/...`` (thin wrappers over
   store.py) so the frontend can list, create, and reload chats.

2. ``POST /api/chat`` — one streamed turn of the pipeline:
   - DeepSeek (if available) picks the SINGLE next tool + semantic args, or replies
     in plain text. Its freedom is limited to *which tool + narration*; all artifact
     dependencies (which graph, which footprint…) are auto-resolved from session
     state, so it can never hallucinate an artifact id and the step logic stays
     deterministic and demo-safe.
   - If DeepSeek is unavailable (no key / DEMO_MODE / API error), a deterministic
     planner advances the canonical pipeline by exactly one step.
   - Exactly one tool runs per turn; the flow then pauses for the user to
     Confirm / Regenerate / Edit / Fork (sent as the next turn).

SSE events match frontend src/types.ts SSEEvent:
    token | tool_start | tool_result | done | error
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
import uuid
from typing import Optional

from fastapi import APIRouter, Body, HTTPException
from fastapi.responses import StreamingResponse

import app_config
import store
from clients import deepseek
from routers import clients as clients_router
from routers import tools as tools_router
from routers.tools import _artifact_dict

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/chat", tags=["chat"])


# ── Session / message / artifact CRUD ─────────────────────────────────────────

@router.get("/sessions")
async def list_sessions():
    return store.list_sessions()


@router.post("/sessions")
async def create_session(title: str = Body("New chat", embed=True)):
    return store.create_session(title)


@router.get("/sessions/{session_id}")
async def get_session(session_id: str):
    sess = store.get_session(session_id)
    if sess is None:
        raise HTTPException(status_code=404, detail=f"Session {session_id!r} not found")
    return sess


@router.get("/sessions/{session_id}/messages")
async def get_messages(session_id: str):
    return store.get_messages(session_id)


@router.get("/sessions/{session_id}/artifacts")
async def get_artifacts(session_id: str):
    return [_artifact_dict(a) for a in store.list_artifacts(session_id)]


@router.patch("/sessions/{session_id}")
async def rename_session(session_id: str, title: str = Body(..., embed=True)):
    sess = store.rename_session(session_id, title)
    if sess is None:
        raise HTTPException(status_code=404, detail=f"Session {session_id!r} not found")
    return sess


@router.delete("/sessions/{session_id}")
async def delete_session(session_id: str):
    if not store.delete_session(session_id):
        raise HTTPException(status_code=404, detail=f"Session {session_id!r} not found")
    return {"deleted": session_id}


# ── Session-state helpers ─────────────────────────────────────────────────────

class _ToolError(Exception):
    """Raised by an executor when a precondition isn't met — surfaced to the user."""


def _latest(session_id: str, types: tuple[str, ...]):
    """Most recent artifact whose type is in ``types`` (or None)."""
    for a in reversed(store.list_artifacts(session_id)):
        if a.type in types:
            return a
    return None


def _present_types(session_id: str) -> set[str]:
    return {a.type for a in store.list_artifacts(session_id)}


def _parse_dims(text: str) -> Optional[dict]:
    """Pull ``12 x 10`` (width × depth, metres) out of a free-text message."""
    m = re.search(r"(\d+(?:\.\d+)?)\s*[x×*]\s*(\d+(?:\.\d+)?)", text or "")
    if m:
        return {"width_m": float(m.group(1)), "depth_m": float(m.group(2))}
    return None


# ── Tool executors ────────────────────────────────────────────────────────────
# Each returns (summary_str, artifact_dict | None). Artifact dependencies are
# resolved from session state; DeepSeek only supplies semantic args.

async def _exec_generate_building_image(sid: str, args: dict):
    prompt = args.get("prompt")
    if not prompt:
        raise _ToolError("Provide a prompt describing the building you want.")
    res = await clients_router.generate_building_image(
        session_id=sid, prompt=prompt,
        aspect_ratio=args.get("aspect_ratio", "4:3"), provider="gemini",
    )
    return ("generate_building_image → exterior building image", res["artifact"])


async def _exec_generate_mesh(sid: str, args: dict):
    img = _latest(sid, ("image",))
    prompt = args.get("prompt")
    if not prompt and img is None:
        raise _ToolError("Need a prompt or a building image to generate a 3D mesh.")
    res = await clients_router.generate_mesh(
        session_id=sid, prompt=prompt,
        image_artifact_id=(img.id if img else None), mode=args.get("mode", "pro"),
    )
    return (f"generate_mesh → GLB mesh ({res.get('status')})", res["artifact"])


async def _exec_classify_typology(sid: str, args: dict):
    img = _latest(sid, ("image",))
    if img is None or not img.file_path:
        raise _ToolError("No building image in this session yet — generate or upload one first.")
    import io
    from PIL import Image
    from pipeline_bridge import classify_typology

    img_path = app_config.DATA_DIR / img.file_path
    pil = Image.open(io.BytesIO(img_path.read_bytes())).convert("RGB")
    result = classify_typology(pil)
    art = store.create_artifact(
        session_id=sid, type="typology", source="generated", step="classify",
        parent_id=img.id,
        payload={
            "typology":          result["typology"],
            "confidence":        result["confidence"],
            "normalized_scores": result.get("normalized_scores", {}),
        },
    )
    return (
        f"classify_typology → {result['typology']} (confidence {result['confidence']:.2f})",
        _artifact_dict(art),
    )


async def _exec_extract_footprint(sid: str, args: dict):
    width, depth, area = args.get("width_m"), args.get("depth_m"), args.get("area_m2")
    if width is None or depth is None:
        # Meshes are mandatory-routed through the Floor Editor (not auto-extracted).
        if _latest(sid, ("mesh",)) is not None:
            raise _ToolError("This session has a 3D mesh — open the Floor Editor (the button on "
                             "the mesh card) to set floor levels and choose the floor outline; "
                             "that produces the footprint.")
        raise _ToolError("Need footprint dimensions (width_m and depth_m), or generate/upload a "
                         "mesh and use the Floor Editor.")
    res = await tools_router.extract_footprint(
        session_id=sid, mesh_artifact_id=None, width_m=width, depth_m=depth, area_m2=area,
    )
    fp = res["footprint"]
    return (f"extract_footprint → {fp['area_m2']:.0f} m², {fp['shape']}", res["artifact"])


async def _exec_retrieve_graph(sid: str, args: dict):
    typ_art = _latest(sid, ("typology",))
    typology = args.get("typology") or (
        typ_art.payload_json.get("typology") if typ_art and typ_art.payload_json else None
    )
    fp = _latest(sid, ("footprint",))
    if not typology:
        raise _ToolError("No typology yet — classify the image or tell me the typology.")
    if fp is None or not fp.payload_json:
        raise _ToolError("No footprint yet — extract a footprint first.")
    res = await tools_router.retrieve_graph(
        session_id=sid, typology=typology,
        area_m2=fp.payload_json.get("area_m2"),
        bed_count=args.get("bed_count"),
        aspect_ratio=fp.payload_json.get("aspect_ratio"),
        shape=fp.payload_json.get("shape"), k=3,
    )
    top = res["results"][0]
    return (f"retrieve_graph → {top['graph_id']} (score {top['score']:.2f})", res["artifact"])


async def _exec_solve_layout(sid: str, args: dict):
    g, f = _latest(sid, ("graph",)), _latest(sid, ("footprint",))
    if g is None or f is None:
        raise _ToolError("Need a retrieved graph and a footprint before solving.")
    res = await tools_router.solve_layout(
        session_id=sid, graph_artifact_id=g.id, footprint_artifact_id=f.id,
        n_max=int(args.get("n_max", 20000)), seed=int(args.get("seed", 42)),
    )
    return (f"solve_layout → {res['mode']} ({len(res['rooms_m'])} rooms)", res["artifact"])


async def _exec_render_plan_2d(sid: str, args: dict):
    p, g = _latest(sid, ("plan2d",)), _latest(sid, ("graph",))
    if p is None or g is None:
        raise _ToolError("Need a solved plan and a graph to render.")
    res = await tools_router.render_plan_2d(
        session_id=sid, plan_artifact_id=p.id, graph_artifact_id=g.id, dpi=160,
    )
    return ("render_plan_2d → labeled 2D plan", res["artifact"])


async def _exec_render_cad(sid: str, args: dict):
    p = _latest(sid, ("plan2d",))
    if p is None:
        raise _ToolError("Need a solved plan before rendering a CAD image.")
    style = args.get("style", "architectural")
    res = await clients_router.render_cad(
        session_id=sid, plan_artifact_id=p.id, style=style, provider="gemini",
    )
    return (f"render_cad → {style} CAD floor plan", res["artifact"])


async def _exec_build_3d(sid: str, args: dict):
    p, g = _latest(sid, ("plan2d",)), _latest(sid, ("graph",))
    if p is None or g is None:
        raise _ToolError("Need a solved plan and a graph to build 3D.")
    res = await tools_router.build_3d_from_solver(
        session_id=sid, plan_artifact_id=p.id, graph_artifact_id=g.id,
        floor_height_m=float(args.get("floor_height_m", 2.7)),
    )
    return (
        f"build_3d_from_solver → {res['kind']}, {res['cell_count']} cells, {res['door_count']} doors",
        res["artifact"],
    )


async def _exec_edit_plan(sid: str, args: dict):
    cad = _latest(sid, ("cad_image",))
    if cad is None:
        raise _ToolError("No CAD image to edit yet.")
    res = await clients_router.edit_plan(
        session_id=sid, cad_artifact_id=cad.id,
        instruction=args.get("instruction", ""), sketch_artifact_id=None, provider="gemini",
    )
    return ("edit_plan → revised CAD image", res["artifact"])


async def _exec_export_3dm(sid: str, args: dict):
    p, g = _latest(sid, ("plan2d",)), _latest(sid, ("graph",))
    if p is None or g is None:
        raise _ToolError("Need a solved plan and a graph to export to Rhino.")
    res = await tools_router.export_3dm(session_id=sid, plan_artifact_id=p.id, graph_artifact_id=g.id)
    return (f"export_3dm → Rhino .3dm ({res['room_count']} rooms)", res["artifact"])


EXECUTORS = {
    "generate_building_image": _exec_generate_building_image,
    "generate_mesh":           _exec_generate_mesh,
    "classify_typology":       _exec_classify_typology,
    "extract_footprint":       _exec_extract_footprint,
    "retrieve_graph":          _exec_retrieve_graph,
    "solve_layout":            _exec_solve_layout,
    "render_plan_2d":          _exec_render_plan_2d,
    "render_cad":              _exec_render_cad,
    "build_3d_from_solver":    _exec_build_3d,
    "edit_plan":               _exec_edit_plan,
    "export_3dm":              _exec_export_3dm,
}


# ── DeepSeek tool schemas (semantic args only; deps auto-resolved) ────────────

def _fn(name: str, description: str, properties: dict, required: Optional[list] = None) -> dict:
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "parameters": {
                "type": "object",
                "properties": properties,
                "required": required or [],
            },
        },
    }


TOOLS = [
    _fn("generate_building_image", "Generate an exterior building image from a text prompt.",
        {"prompt": {"type": "string", "description": "Description of the building/scene."},
         "aspect_ratio": {"type": "string", "enum": ["1:1", "3:4", "4:3", "16:9", "9:16"]}},
        ["prompt"]),
    _fn("generate_mesh", "Generate a 3D GLB mesh from the session's building image or a prompt.",
        {"prompt": {"type": "string"}, "mode": {"type": "string", "enum": ["pro", "rapid"]}}),
    _fn("classify_typology", "Classify the architectural typology of the session's building image (CLIP).",
        {}),
    _fn("extract_footprint", "Extract the building footprint from the mesh, or from explicit dimensions.",
        {"width_m": {"type": "number"}, "depth_m": {"type": "number"}, "area_m2": {"type": "number"}}),
    _fn("retrieve_graph", "Retrieve the best-fit typology graph from the theory corpus for the current footprint.",
        {"typology": {"type": "string"}, "bed_count": {"type": "number"}}),
    _fn("solve_layout", "Solve the room layout (rooms → rectangles) from the retrieved graph + footprint.", {}),
    _fn("render_plan_2d", "Render a labeled 2D floor-plan PNG from the solved layout.", {}),
    _fn("render_cad", "Render a realistic CAD floor-plan image from the solved plan (Nano Banana Pro).",
        {"style": {"type": "string", "enum": ["architectural", "technical", "isometric"]}}),
    _fn("build_3d_from_solver", "Build a 3D GLB model from the solved layout (room prisms + doors).", {}),
    _fn("edit_plan", "Revise the current CAD plan image from a natural-language instruction.",
        {"instruction": {"type": "string"}}, ["instruction"]),
    _fn("export_3dm", "Export the solved layout to a Rhino .3dm file (CAD-ready output).", {}),
]

_SYSTEM_PROMPT = (
    "You are the orchestrator for an architectural pipeline that turns a building "
    "image or prompt into a topology-faithful, theory-grounded floor plan and 3D model.\n"
    "Canonical order: (optional) generate_building_image / generate_mesh → classify_typology "
    "→ extract_footprint → retrieve_graph → solve_layout → render_cad (and/or render_plan_2d / "
    "build_3d_from_solver). The solver is the source of truth for the room arrangement; "
    "render_cad only makes it photorealistic.\n"
    "If the session has a 3D mesh but no footprint yet, do NOT call extract_footprint — "
    "instead tell the user to open the Floor Editor (a button on the mesh artifact) to set "
    "the building height and floor levels and choose the floor outline; that produces the "
    "footprint. extract_footprint is only for the dimensions path (no mesh).\n"
    "Pick the SINGLE next tool that advances the pipeline given what already exists, then stop. "
    "You only choose the tool and its semantic arguments — artifact dependencies are wired "
    "automatically. If the user is asking a question, needs to confirm, or you lack information, "
    "reply in plain text instead of calling a tool."
)


# ── Deterministic fallback planner ────────────────────────────────────────────

def _deterministic_next(sid: str, user_message: str) -> tuple[Optional[str], dict]:
    """Advance the canonical pipeline by one step. Returns (tool_name|None, args).

    When tool_name is None, args carries a 'message' for a plain-text reply.
    """
    present = _present_types(sid)
    text = (user_message or "").lower()

    if "export" in text and "plan2d" in present:
        return ("export_3dm", {})

    if not (present & {"image", "mesh", "typology"}):
        if any(k in text for k in ("generate", "create", "design", "make", "render a building")):
            return ("generate_building_image", {"prompt": user_message})
        return (None, {"message": "To begin, describe a building for me to generate, "
                                  "or upload a photo / 3D mesh."})
    if "typology" not in present:
        if "image" in present:
            return ("classify_typology", {})
        return (None, {"message": "Upload or generate a building image so I can classify the typology."})
    if "footprint" not in present:
        dims = _parse_dims(text)
        if dims:
            return ("extract_footprint", dims)
        if "mesh" in present:
            return (None, {"message": "Mesh ready. Open the Floor Editor (the button on the "
                                      "mesh card) to set the overall height and floor levels, "
                                      "then pick the floor outline to use as the footprint."})
        return (None, {"message": "Give me footprint dimensions like `12 x 10 m`, "
                                  "or generate/upload a mesh to use the Floor Editor."})
    if "graph" not in present:
        return ("retrieve_graph", {})
    if "plan2d" not in present:
        return ("solve_layout", {})
    if "cad_image" not in present:
        return ("render_cad", {"style": "architectural"})
    if "model3d" not in present:
        return ("build_3d_from_solver", {})
    return (None, {"message": "The pipeline is complete — you have a CAD plan and a 3D model. "
                              "You can edit, fork, or export."})


# ── DeepSeek decision ──────────────────────────────────────────────────────────

async def _deepseek_decide(sid: str, user_message: str):
    """Return ('tool', name, args) | ('text', narration) | None (→ fallback)."""
    present = sorted(_present_types(sid))
    system = (
        _SYSTEM_PROMPT
        + f"\n\nArtifacts already in this session: {present or 'none'}."
    )
    msgs = [{"role": "system", "content": system}]
    for m in store.get_messages(sid)[-12:]:
        if m.role == "tool":
            msgs.append({"role": "assistant", "content": f"[tool {m.tool_name}] {m.content}"})
        else:
            msgs.append({"role": m.role, "content": m.content or ""})

    try:
        reply = await asyncio.to_thread(deepseek.chat_completion, msgs, TOOLS, "auto")
    except Exception as exc:
        logger.warning("DeepSeek decide failed (%s) — using deterministic planner", exc)
        return None

    tool_calls = reply.get("tool_calls")
    if tool_calls:
        fn = tool_calls[0]["function"]
        try:
            args = json.loads(fn.get("arguments") or "{}")
        except Exception:
            args = {}
        return ("tool", fn["name"], args if isinstance(args, dict) else {})
    return ("text", reply.get("content") or "")


# ── /api/chat (SSE) ─────────────────────────────────────────────────────────

def _sse(event: dict) -> str:
    return f"data: {json.dumps(event)}\n\n"


async def _event_stream(sid: str, user_message: str):
    # 1. Decide: DeepSeek (if live) → else deterministic planner
    decision = await _deepseek_decide(sid, user_message) if deepseek.available() else None
    if decision is None:
        name, args = _deterministic_next(sid, user_message)
        decision = ("tool", name, args) if name else ("text", args.get("message", ""))

    # 2. Plain-text reply (clarification / Q&A / pipeline complete)
    if decision[0] == "text":
        narration = decision[1] or "How can I help with the pipeline?"
        store.add_message(sid, "assistant", narration)
        yield _sse({"type": "token", "content": narration})
        yield _sse({"type": "done", "message_id": uuid.uuid4().hex, "artifact_ids": []})
        return

    # 3. Run exactly one tool
    name, args = decision[1], decision[2]
    if name not in EXECUTORS:
        msg = f"Unknown tool: {name}"
        store.add_message(sid, "assistant", msg)
        yield _sse({"type": "error", "message": msg})
        return

    yield _sse({"type": "tool_start", "tool_name": name, "args": args})
    try:
        summary, artifact = await EXECUTORS[name](sid, args)
    except _ToolError as te:
        store.add_message(sid, "assistant", str(te))
        yield _sse({"type": "token", "content": str(te)})
        yield _sse({"type": "done", "message_id": uuid.uuid4().hex, "artifact_ids": []})
        return
    except Exception as exc:
        logger.exception("tool %s failed", name)
        yield _sse({"type": "error", "message": f"{name} failed: {exc}"})
        return

    store.touch_session(sid)
    art_id = artifact["id"] if artifact else None
    tool_msg = store.add_message(sid, "tool", summary, tool_name=name, tool_args=args, artifact_id=art_id)
    if artifact:
        yield _sse({"type": "tool_result", "tool_name": name, "artifact": artifact})

    follow = f"{summary}. Confirm to continue, or ask me to regenerate, edit, or fork."
    store.add_message(sid, "assistant", follow)
    yield _sse({"type": "token", "content": follow})
    yield _sse({"type": "done", "message_id": tool_msg.id, "artifact_ids": [art_id] if art_id else []})


@router.post("")
async def chat(
    session_id:        str           = Body(...),
    message:           str           = Body(...),
    image_artifact_id: Optional[str] = Body(None),
    mesh_artifact_id:  Optional[str] = Body(None),
):
    """Stream one orchestrated turn as Server-Sent Events."""
    if store.get_session(session_id) is None:
        raise HTTPException(status_code=404, detail=f"Session {session_id!r} not found")

    store.add_message(session_id, "user", message)
    store.touch_session(session_id)

    return StreamingResponse(
        _event_stream(session_id, message),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
