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


def _last_assistant(session_id: str) -> str:
    """The most recent assistant message text (used to gate mesh confirmation)."""
    for m in reversed(store.get_messages(session_id)):
        if m.role == "assistant":
            return m.content or ""
    return ""


def _parse_dims(text: str) -> Optional[dict]:
    """Pull ``12 x 10`` (width × depth, metres) out of a free-text message."""
    m = re.search(r"(\d+(?:\.\d+)?)\s*[x×*]\s*(\d+(?:\.\d+)?)", text or "")
    if m:
        return {"width_m": float(m.group(1)), "depth_m": float(m.group(2))}
    return None


_CORPUS_TYPOLOGIES: Optional[set[str]] = None


def _corpus_typologies() -> set[str]:
    """Typology labels that actually have a theory graph in the corpus (cached).

    Read from the corpus (not hardcoded) so adding a typology JSON is enough.
    """
    global _CORPUS_TYPOLOGIES
    if _CORPUS_TYPOLOGIES is None:
        try:
            from pipeline_bridge import load_corpus
            _CORPUS_TYPOLOGIES = {
                (e.get("typology") or "").lower() for e in load_corpus() if e.get("typology")
            }
        except Exception:
            _CORPUS_TYPOLOGIES = {"haussmannian", "existenzminimum"}
        _CORPUS_TYPOLOGIES.discard("")
    return _CORPUS_TYPOLOGIES


_SWITCH_CUES = ("use ", "switch", "instead", "apply", "proceed with", "change to",
                "go with", "prefer", "rather", "set typology", "typology to", "make it")


def _detect_typology_override(text: str) -> Optional[str]:
    """Best-effort extraction of a typology the user wants to switch to.

    Only used by the deterministic fallback planner; when DeepSeek is live it calls
    set_typology directly with the correct argument.
    """
    available = _corpus_typologies()
    present = [t for t in available if t in text]
    if not present:
        return None
    if text.strip() in available:                       # message is just the typology
        return text.strip()
    if not any(c in text for c in _SWITCH_CUES):
        return None
    for cue in ("proceed with", "go with", "switch to", "change to", "use ", "apply ", "make it ", "to "):
        i = text.find(cue)
        if i != -1:
            after = text[i + len(cue):]
            for t in present:
                if t in after:
                    return t
    if "instead" in text:                               # "X instead of Y" → X is the target
        before = text[:text.find("instead")]
        for t in present:
            if t in before:
                return t
    return present[0]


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

    def _run_clip():
        import io
        from PIL import Image
        from pipeline_bridge import classify_typology
        img_path = app_config.DATA_DIR / img.file_path
        pil = Image.open(io.BytesIO(img_path.read_bytes())).convert("RGB")
        return classify_typology(pil)

    result = await asyncio.to_thread(_run_clip)   # CLIP is blocking → keep loop free
    best   = result["typology"]
    conf   = float(result["confidence"])
    art = store.create_artifact(
        session_id=sid, type="typology", source="generated", step="classify",
        parent_id=img.id,
        payload={
            "typology":          best,
            "confidence":        conf,
            "normalized_scores": result.get("normalized_scores", {}),
        },
    )

    # Reframe as a *suggested best fit*, not ground truth: the typology choice drives
    # the floor-plan arrangement and the user can override it.
    available = _corpus_typologies()
    others    = sorted(a for a in available if a != best)
    follow = (
        f"We think the typology that would best fit this building is **{best}** "
        f"(CLIP similarity {round(conf * 100)}%). The typology you choose determines the "
        f"floor-plan arrangement — it isn't a claim about what the building actually is.\n"
    )
    if best in available:
        follow += (
            f"Confirm to continue with **{best}**"
            + (f", or switch — e.g. say \"use {others[0]}\"." if others else ".")
        )
    else:
        follow += (
            f"Heads-up: **{best}** has no theory graph yet, so pick one that does — "
            f"{', '.join(sorted(available))} (e.g. say \"use {sorted(available)[0]}\")."
        )
    return (f"classify_typology → {best} (similarity {conf:.2f})", _artifact_dict(art), follow)


async def _exec_set_typology(sid: str, args: dict):
    typ = (args.get("typology") or "").strip().lower()
    available = _corpus_typologies()
    if not typ:
        raise _ToolError(f"Which typology? Available: {', '.join(sorted(available))}.")
    if typ not in available:
        match = next((a for a in available if a in typ or typ in a), None)
        if match is None:
            raise _ToolError(f"'{typ}' has no theory graph. Available: {', '.join(sorted(available))}.")
        typ = match
    prev   = _latest(sid, ("typology",))
    scores = (prev.payload_json.get("normalized_scores", {}) if (prev and prev.payload_json) else {}) or {}
    conf   = float(scores.get(typ, 1.0))
    art = store.create_artifact(
        session_id=sid, type="typology", source="generated", step="set_typology",
        payload={"typology": typ, "confidence": conf, "normalized_scores": scores, "user_selected": True},
    )
    return (
        f"set_typology → {typ} (user choice)",
        _artifact_dict(art),
        f"Using **{typ}** for the floor-plan arrangement (your choice). "
        f"Confirm to continue, or switch again anytime.",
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
    # Exclude graphs already retrieved this session so 'regenerate' cycles to the next.
    tried = [a.payload_json.get("graph_id") for a in store.list_artifacts(sid)
             if a.type == "graph" and a.payload_json and a.payload_json.get("graph_id")]
    res = await tools_router.retrieve_graph(
        session_id=sid, typology=typology,
        area_m2=fp.payload_json.get("area_m2"),
        bed_count=args.get("bed_count"),
        aspect_ratio=fp.payload_json.get("aspect_ratio"),
        shape=fp.payload_json.get("shape"), k=3,
        exclude=tried or None, graph_id=args.get("graph_id"),
    )
    art = res["artifact"]
    p = art.get("payload_json") or {}
    return (f"retrieve_graph → {p.get('graph_id', '?')} (score {float(p.get('score', 0)):.2f})", art)


async def _exec_solve_layout(sid: str, args: dict):
    g, f = _latest(sid, ("graph",)), _latest(sid, ("footprint",))
    if g is None or f is None:
        raise _ToolError("Need a retrieved graph and a footprint before solving.")
    res = await tools_router.solve_layout(
        session_id=sid, graph_artifact_id=g.id, footprint_artifact_id=f.id,
        n_max=int(args.get("n_max", 20000)), seed=int(args.get("seed", 42)),
    )
    mode = res.get("mode", "unknown")
    summary = f"solve_layout → {mode} ({len(res['rooms_m'])} rooms)"
    if "infeasible" in mode:
        follow = (
            f"The layout solver reports **{mode}** — this room program needs more minimum-width "
            f"rooms than the current footprint allows. That's a documented limit of the rule-based "
            f"solver, not a crash, and the topology is still valid. Options:\n\n"
            f"- **Try a different graph** — say *regenerate the graph* and I'll pick the next-best variant.\n"
            f"- **Enlarge the footprint** — give bigger dimensions (e.g. `14 x 9 m`) or pick a larger floor in the Floor Editor.\n"
            f"- **Continue anyway** — say *continue* and I'll render the CAD plan from the valid topology.\n\n"
            f"(The CAD render fits the topology into the real outline, so it can still produce a usable plan.)"
        )
        return (summary, res["artifact"], follow)
    return (summary, res["artifact"])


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
    "set_typology":            _exec_set_typology,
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
    _fn("set_typology", "Set or override the typology to use when the user wants a different one than "
                        "the classifier's suggested best fit. The typology determines the floor-plan arrangement.",
        {"typology": {"type": "string", "description": "e.g. 'haussmannian' or 'existenzminimum'"}}, ["typology"]),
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
    "→ extract_footprint → retrieve_graph → solve_layout → render_plan_2d → render_cad → "
    "build_3d_from_solver. solve_layout is the source of truth for the room arrangement; "
    "render_plan_2d draws the labeled 2D plan from it, and render_cad only makes it photorealistic.\n"
    "If the session has a 3D mesh but no footprint yet, do NOT call extract_footprint — "
    "instead tell the user to open the Floor Editor (a button on the mesh artifact) to set "
    "the building height and floor levels and choose the floor outline; that produces the "
    "footprint. extract_footprint is only for the dimensions path (no mesh).\n"
    "If there is a building image but no 3D mesh and no footprint yet, the next step is the mesh — "
    "but generate_mesh calls the Tencent Hunyuan API and COSTS credits, so first OFFER it and ask the "
    "user to confirm; only call generate_mesh after they reply confirm. After the mesh exists, the user "
    "opens the Floor Editor to produce the footprint.\n"
    "The classifier's typology is only a SUGGESTED best fit, not ground truth — the user may "
    "override it. If the user wants a different typology (e.g. 'use existenzminimum'), call "
    "set_typology with their choice; the typology determines the floor-plan arrangement.\n"
    "If solve_layout returns an infeasible result, do NOT dead-end: offer to try a different graph "
    "(call retrieve_graph again — it picks another variant), enlarge the footprint, or continue to "
    "render anyway. After render_cad, call build_3d_from_solver to produce the 3D model before telling "
    "the user the pipeline is complete.\n"
    "If there is a 3D mesh and/or footprint but NO building photo (e.g. the user started from a mesh), "
    "do NOT ask for an image — ask which typology to use (call set_typology) or offer to attach one.\n"
    "You are given a SESSION STATE block each turn. Trust it absolutely: NEVER tell the user an artifact "
    "was produced unless it is PRESENT there, and NEVER re-ask for one that is already PRESENT. Prefer the "
    "RECOMMENDED NEXT STEP unless the user is redirecting (overriding typology, regenerating, editing, "
    "asking a question). The GOAL is a CAD plan image AND a 3D model: keep advancing "
    "(…→ solve_layout → render_cad → build_3d_from_solver) until BOTH are PRESENT, and only then say the "
    "pipeline is complete.\n"
    "Do NOT re-run a step whose artifact is already PRESENT unless the user explicitly asks to regenerate. "
    "If the user asks a question or questions a decision (e.g. a message starting with 'why'), answer in "
    "plain text — do NOT call a tool.\n"
    "Format every reply in clean, concise Markdown — short paragraphs and bullet lists, bold for key "
    "terms. Do NOT use Markdown tables.\n"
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

    override = _detect_typology_override(text)
    if override and (present & {"image", "mesh", "typology"}):
        return ("set_typology", {"typology": override})

    if "regenerate" in text:
        if "graph" in text and "graph" in present:
            return ("retrieve_graph", {})            # executor excludes tried graphs → next variant
        if ("plan" in text or "layout" in text or "solve" in text) and {"graph", "footprint"} <= present:
            import random as _r
            return ("solve_layout", {"seed": _r.randint(1, 99999)})

    if not (present & {"image", "mesh", "typology"}):
        if any(k in text for k in ("generate", "create", "design", "make", "render a building")):
            return ("generate_building_image", {"prompt": user_message})
        return (None, {"message": "To begin, describe a building for me to generate, "
                                  "or upload a photo / 3D mesh."})
    if "typology" not in present:
        if "image" in present:
            return ("classify_typology", {})
        # No photo to classify (mesh-first or dims-first) → ask the user to choose a typology
        # instead of demanding an image. They can also attach a matching image.
        avail = ", ".join(sorted(_corpus_typologies()))
        return (None, {"message": f"I don't have a building photo to classify, so tell me which typology "
                                  f"to use for the layout — {avail} (e.g. say \"use existenzminimum\"). "
                                  f"Or attach a matching building image and I'll classify it with CLIP."})
    if "footprint" not in present:
        dims = _parse_dims(text)
        if dims:
            return ("extract_footprint", dims)
        if "mesh" in present:
            return (None, {"message": "Mesh ready. Open the Floor Editor (the button on the "
                                      "mesh card) to set the overall height and floor levels, "
                                      "then pick the floor outline to use as the footprint."})
        if "image" in present:
            # Mesh generation costs Tencent credits → offer it, only run on explicit confirm.
            affirm = any(w in text for w in ("confirm", "yes", "go ahead", "proceed", "sure",
                                             "do it", "generate the mesh", "generate mesh",
                                             "create the mesh", "make the mesh", "build the mesh"))
            explicit = any(w in text for w in ("generate the mesh", "generate mesh", "create the mesh",
                                               "make the mesh", "build the mesh", "make a mesh"))
            asked = "tencent hunyuan" in _last_assistant(sid).lower()
            if explicit or (asked and affirm):
                return ("generate_mesh", {})
            return (None, {"message": "Ready to generate the **3D mesh** from your image. "
                                      "⚠ This calls the Tencent Hunyuan API and uses credits — reply "
                                      "**confirm** to proceed. (Or give footprint dimensions like "
                                      "`12 x 10 m` to skip the mesh and go straight to the layout.)"})
        return (None, {"message": "Give me footprint dimensions like `12 x 10 m`, "
                                  "or generate/upload a mesh to use the Floor Editor."})
    # Use artifact recency (not mere presence) so re-running an upstream step
    # (e.g. regenerate the graph) flows through to a fresh plan → CAD → 3D.
    g_art   = _latest(sid, ("graph",))
    p_art   = _latest(sid, ("plan2d",))
    cad_art = _latest(sid, ("cad_image",))
    m_art   = _latest(sid, ("model3d",))
    if g_art is None:
        return ("retrieve_graph", {})
    if p_art is None or p_art.created_at < g_art.created_at:
        return ("solve_layout", {})
    # Labeled 2D plan (matplotlib, with room names + areas) — show it right after solving
    # so the user sees the solved layout in 2D, not only the later CAD/3D renders.
    plan_png = None
    for _a in store.list_artifacts(sid):
        if _a.type == "image" and _a.step == "render":   # render_plan_2d output
            plan_png = _a                                  # list is created_at ASC → newest wins
    if plan_png is None or plan_png.created_at < p_art.created_at:
        return ("render_plan_2d", {})
    if cad_art is None or cad_art.created_at < p_art.created_at:
        return ("render_cad", {"style": "architectural"})
    if m_art is None or m_art.created_at < p_art.created_at:
        return ("build_3d_from_solver", {})
    return (None, {"message": "The pipeline is complete — you have a CAD plan and a 3D model. "
                              "You can edit, fork, or export."})


# ── Pipeline state (grounds DeepSeek so it stops hallucinating progress) ──────

def _pipeline_state(sid: str) -> tuple[str, Optional[str]]:
    """Compact, authoritative description of what exists + the recommended next step.

    Fed to DeepSeek every turn so it never claims an artifact that doesn't exist, never
    re-asks for one that does, and knows the real goal. Returns (state_block, next_tool).
    """
    arts = store.list_artifacts(sid)

    def latest(t):
        xs = [a for a in arts if a.type == t]
        return xs[-1] if xs else None

    img, mesh, fp, typ = latest("image"), latest("mesh"), latest("footprint"), latest("typology")
    graph, plan, cad, m3d = latest("graph"), latest("plan2d"), latest("cad_image"), latest("model3d")

    def mark(a, extra=""):
        return "MISSING" if not a else ("PRESENT" + (f" ({extra})" if extra else ""))

    fp_x  = (f"{fp.payload_json.get('area_m2','?')} m2, {fp.payload_json.get('shape','?')}"
             if fp and fp.payload_json else "")
    typ_x = ((typ.payload_json.get('typology', '?') +
              (", user-chosen" if typ.payload_json.get('user_selected') else ", from CLIP"))
             if typ and typ.payload_json else "")
    gr_x  = graph.payload_json.get('graph_id', '') if (graph and graph.payload_json) else ""
    pl_x  = plan.payload_json.get('mode', '') if (plan and plan.payload_json) else ""

    lines = [
        f"- building image: {mark(img, img.source if img else '')}",
        f"- 3D mesh: {mark(mesh)}",
        f"- footprint: {mark(fp, fp_x)}",
        f"- typology: {mark(typ, typ_x)}",
        f"- typology graph: {mark(graph, gr_x)}",
        f"- solved plan: {mark(plan, pl_x)}",
        f"- CAD plan image: {mark(cad)}",
        f"- 3D model: {mark(m3d)}",
    ]
    next_tool, next_args = _deterministic_next(sid, "")
    rec = next_tool if next_tool else next_args.get("message", "ask the user how to proceed")
    block = (
        "SESSION STATE — authoritative; trust THIS over your own memory of the chat:\n"
        + "\n".join(lines)
        + "\nGOAL: from a solved, theory-grounded layout produce BOTH a CAD plan image AND a 3D model "
          "(then optional export). The pipeline is complete ONLY when 'CAD plan image' and '3D model' "
          "are PRESENT.\n"
        + f"RECOMMENDED NEXT STEP: {rec}"
    )
    return block, next_tool


def _is_confirm(text: str) -> bool:
    """True when the user is clearly approving / advancing (Confirm button or typed)."""
    t = (text or "").lower()
    return any(w in t for w in ("confirm", "continue", "next step", "proceed",
                                "go ahead", "looks good", "approved", "sounds good"))


# ── DeepSeek decision ──────────────────────────────────────────────────────────

async def _deepseek_decide(sid: str, user_message: str):
    """Return ('tool', name, args) | ('text', narration) | None (→ fallback)."""
    state_block, _next = _pipeline_state(sid)
    system = _SYSTEM_PROMPT + "\n\n" + state_block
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

    # 1b. Safety net: a clear "confirm/continue" must ADVANCE along the canonical next
    #     step — never re-run a finished step and never just chat. This OVERRIDES DeepSeek
    #     even when it picked a (wrong) tool, e.g. regenerating the building image on a
    #     plain "confirm", or declaring the pipeline complete mid-way.
    if _is_confirm(user_message):
        nm, nargs = _deterministic_next(sid, user_message)
        if nm:
            decision = ("tool", nm, nargs)
        elif decision[0] == "tool":
            # Canonical next is a user action (mesh-cost offer / pipeline complete) — show
            # that guidance instead of letting the model redo an already-finished step.
            decision = ("text", nargs.get("message", "") or "Done — what would you like next?")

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
        out = await EXECUTORS[name](sid, args)
    except _ToolError as te:
        store.add_message(sid, "assistant", str(te))
        yield _sse({"type": "token", "content": str(te)})
        yield _sse({"type": "done", "message_id": uuid.uuid4().hex, "artifact_ids": []})
        return
    except Exception as exc:
        logger.exception("tool %s failed", name)
        yield _sse({"type": "error", "message": f"{name} failed: {exc}"})
        return

    # Executors return (summary, artifact) or (summary, artifact, custom_follow_up).
    if len(out) == 3:
        summary, artifact, custom_follow = out
    else:
        summary, artifact = out
        custom_follow = None

    store.touch_session(sid)
    art_id = artifact["id"] if artifact else None
    tool_msg = store.add_message(sid, "tool", summary, tool_name=name, tool_args=args, artifact_id=art_id)
    if artifact:
        yield _sse({"type": "tool_result", "tool_name": name, "artifact": artifact})

    follow = custom_follow or f"{summary}. Confirm to continue, or ask me to regenerate, edit, or fork."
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
