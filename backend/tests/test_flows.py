"""End-to-end flow checks (DEMO mode, deterministic planner).

Verifies the pipeline actually reaches its GOAL — a CAD image AND a 3D model — and that
the mesh-first entry point asks for a typology instead of demanding a building photo.
"""

import os
os.environ["APP_DEMO_MODE"] = "true"

import pytest
from fastapi.testclient import TestClient

import app_config
app_config.DEMO_MODE = True

import main
import store
from routers import orchestrator as orch


@pytest.fixture(scope="module")
def client():
    with TestClient(main.app) as c:
        yield c


def _drive(client, sid, message):
    r = client.post("/api/chat", json={"session_id": sid, "message": message})
    assert r.status_code == 200, r.text
    return r


def test_mesh_first_flow_reaches_cad_and_3d(client):
    """Mesh-first: footprint set → asks for typology → drives through to CAD + 3D."""
    sid = client.post("/api/chat/sessions", json={"title": "flow-mesh"}).json()["id"]
    # Simulate the post-Floor-Editor state: a mesh + a chosen footprint.
    store.create_artifact(session_id=sid, type="mesh", source="uploaded", step="mesh",
                          blob_bytes=b"glTF\x00\x00", ext="glb", mime="model/gltf-binary")
    store.create_artifact(session_id=sid, type="footprint", source="generated", step="footprint",
                          payload={"area_m2": 75.0, "aspect_ratio": 1.2, "shape": "rectangle",
                                   "bbox": [0, 0, 10, 7.5],
                                   "polygon_wkt": "POLYGON((0 0, 10 0, 10 7.5, 0 7.5, 0 0))"})

    # Mesh-first → ask which typology (never demand an image).
    name, args = orch._deterministic_next(sid, "continue")
    assert name is None and "typology" in args["message"].lower()

    # Pick a typology, then confirm through the rest of the pipeline.
    _drive(client, sid, "use existenzminimum")
    for _ in range(8):
        _, nxt = orch._pipeline_state(sid)
        if nxt is None:
            break
        _drive(client, sid, "continue")

    types = {a.type for a in store.list_artifacts(sid)}
    assert {"typology", "graph", "plan2d", "cad_image", "model3d"} <= types

    # The labeled 2D plan (render_plan_2d) is rendered in the flow — not only the CAD/3D.
    render_imgs = [a for a in store.list_artifacts(sid) if a.type == "image" and a.step == "render"]
    assert render_imgs and render_imgs[-1].file_path

    # The state block now reports the goal reached (no further step).
    _block, nxt = orch._pipeline_state(sid)
    assert nxt is None
