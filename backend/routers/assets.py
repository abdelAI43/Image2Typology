"""Asset library — list every image/mesh ever used, and re-attach one into a chat.

Lets a new chat reuse a building image or mesh produced/uploaded in any earlier
session: pick it from the library and it is copied (blob + payload) into the
current session as a fresh artifact, with a chat message so its card renders.
"""

from __future__ import annotations

from fastapi import APIRouter, Body, HTTPException

import app_config
import store

router = APIRouter(prefix="/api/assets", tags=["assets"])


@router.get("")
async def list_assets():
    """Unique image + mesh assets across every session, newest first, each enriched with
    a `label` and a `thumbnail` so meshes are distinguishable (not just a bare "MESH")."""
    out = []
    for a in store.list_assets(("image", "mesh")):
        d = store.artifact_to_dict(a)
        if a.type == "mesh":
            fn = (a.payload_json or {}).get("filename") or ""
            stem = fn.rsplit(".", 1)[0] if fn else ""
            # A machine-generated name (long hex stem, e.g. "c3ced30…obj") is noise —
            # fall back to a short content hash so tiles stay distinguishable but clean.
            hashy = len(stem) >= 16 and all(c in "0123456789abcdefABCDEF" for c in stem)
            if fn and not hashy:
                d["label"] = fn
            elif a.file_hash:
                d["label"] = f"mesh · {a.file_hash[:8]}"
            else:
                d["label"] = "mesh"
            # Thumbnail = the source building image this mesh was generated from, if any.
            thumb = None
            if a.parent_id:
                p = store.get_artifact(a.parent_id)
                if p is not None and p.type == "image" and p.file_path:
                    thumb = p.file_path
            d["thumbnail"] = thumb
        else:
            d["label"] = "image"
            d["thumbnail"] = a.file_path
        out.append(d)
    return {"assets": out}


@router.post("/attach")
async def attach_asset(
    session_id:  str = Body(...),
    artifact_id: str = Body(...),
):
    """Copy an existing asset into ``session_id`` as a new artifact (+ a message)."""
    if store.get_session(session_id) is None:
        raise HTTPException(status_code=404, detail=f"Session {session_id!r} not found")
    src = store.get_artifact(artifact_id)
    if src is None:
        raise HTTPException(status_code=404, detail=f"Artifact {artifact_id!r} not found")
    if src.type not in ("image", "mesh"):
        raise HTTPException(status_code=422, detail=f"Only image/mesh assets can be attached, not {src.type!r}")

    # If this session already holds the same content, reuse it — never duplicate.
    if src.file_hash:
        for a in store.list_artifacts(session_id):
            if a.type == src.type and a.file_hash == src.file_hash:
                return {"artifact": store.artifact_to_dict(a), "reused": True}

    blob = None
    ext = "bin"
    if src.file_path:
        p = app_config.DATA_DIR / src.file_path
        if p.exists():
            blob = p.read_bytes()
            ext = src.file_path.rsplit(".", 1)[-1] if "." in src.file_path else ext

    new = store.create_artifact(
        session_id=session_id,
        type=src.type,
        source="uploaded",                       # re-used into this session
        step=src.step or src.type,
        payload=src.payload_json,                # carries an image's original prompt → CAD style
        blob_bytes=blob,
        ext=ext,
        mime=src.mime,
    )
    label = "image" if src.type == "image" else "mesh"
    store.add_message(
        session_id, "tool", f"Attached {label} from library",
        tool_name=f"attach_{src.type}", artifact_id=new.id,
    )
    return {"artifact": store.artifact_to_dict(new)}
