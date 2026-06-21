"""Debug-round fixes: mesh upload+normalisation, image→mesh planner, typology override.

All run under DEMO_MODE (deterministic planner, no network).
"""

import io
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


def _seed_image_and_typology(client, title: str, typ: str = "haussmannian") -> str:
    sid = client.post("/api/chat/sessions", json={"title": title}).json()["id"]
    store.create_artifact(session_id=sid, type="image", source="uploaded", step="classify",
                          blob_bytes=b"\x89PNG\r\n\x1a\n", ext="png", mime="image/png")
    store.create_artifact(session_id=sid, type="typology", source="generated", step="classify",
                          payload={"typology": typ, "confidence": 0.21,
                                   "normalized_scores": {"haussmannian": 0.6, "existenzminimum": 0.4}})
    return sid


def test_upload_mesh_returns_loadable_glb(client):
    """An uploaded OBJ is stored as a real GLB mesh artifact (viewer-loadable)."""
    import trimesh
    sid = client.post("/api/chat/sessions", json={"title": "upload"}).json()["id"]
    obj = trimesh.creation.box(extents=[3, 4, 2.7]).export(file_type="obj")
    obj_bytes = obj.encode() if isinstance(obj, str) else obj

    r = client.post(
        "/api/tools/upload_mesh",
        data={"session_id": sid},
        files={"mesh": ("box.obj", io.BytesIO(obj_bytes), "text/plain")},
    )
    assert r.status_code == 200, r.text
    art = r.json()["artifact"]
    assert art["type"] == "mesh"
    assert art["source"] == "uploaded"
    assert art["file_path"].endswith(".glb")           # normalised to GLB

    # The stored blob is genuine GLB (magic bytes), not OBJ-under-a-.glb-name.
    blob = (app_config.DATA_DIR / art["file_path"]).read_bytes()
    assert blob[:4] == b"glTF"


def test_planner_mesh_confirm_gate(client):
    """Mesh generation (costs Tencent credits) is offered, not auto-run, until confirmed."""
    sid = _seed_image_and_typology(client, "b4")
    # No confirmation → an offer (no tool), mentioning the cost.
    name, args = orch._deterministic_next(sid, "continue")
    assert name is None
    assert "confirm" in args["message"].lower()
    # Explicit request → generate.
    name2, _ = orch._deterministic_next(sid, "generate the mesh")
    assert name2 == "generate_mesh"
    # A bare 'confirm' AFTER the offer was shown → generate.
    store.add_message(sid, "assistant",
                      "Ready to generate the 3D mesh — this calls the Tencent Hunyuan API and uses credits.")
    name3, _ = orch._deterministic_next(sid, "confirm")
    assert name3 == "generate_mesh"


def test_planner_detects_typology_override(client):
    sid = _seed_image_and_typology(client, "b5")
    name, args = orch._deterministic_next(sid, "let's use existenzminimum instead")
    assert name == "set_typology"
    assert args["typology"] == "existenzminimum"


def test_typology_override_via_chat_creates_user_selected(client):
    """Overriding through the chat endpoint creates a user-selected typology artifact."""
    sid = _seed_image_and_typology(client, "override")
    r = client.post("/api/chat", json={"session_id": sid, "message": "use existenzminimum instead"})
    assert r.status_code == 200, r.text
    typ = [a for a in store.list_artifacts(sid) if a.type == "typology"][-1]
    assert typ.payload_json["typology"] == "existenzminimum"
    assert typ.payload_json.get("user_selected") is True


def test_assets_list_and_attach_carries_payload(client):
    """The cross-session asset library lists assets and re-attaches them (with a message)."""
    a = client.post("/api/chat/sessions", json={"title": "A"}).json()["id"]
    art = store.create_artifact(
        session_id=a, type="image", source="generated", step="image",
        blob_bytes=b"\x89PNG\r\n\x1a\n", ext="png", mime="image/png",
        payload={"prompt": "a modernist concrete villa"},
    )
    assets = client.get("/api/assets").json()["assets"]
    assert any(x["id"] == art.id for x in assets)

    b = client.post("/api/chat/sessions", json={"title": "B"}).json()["id"]
    r = client.post("/api/assets/attach", json={"session_id": b, "artifact_id": art.id})
    assert r.status_code == 200, r.text
    new = r.json()["artifact"]
    assert new["type"] == "image" and new["session_id"] == b
    assert new["payload_json"]["prompt"] == "a modernist concrete villa"   # carries CAD style
    assert any(m.artifact_id == new["id"] for m in store.get_messages(b))   # message → card renders


def test_retrieve_excludes_tried_graph(client):
    """'regenerate the graph' picks a different variant (exclude works)."""
    sid = client.post("/api/chat/sessions", json={"title": "rg"}).json()["id"]
    r1 = client.post("/api/tools/retrieve_graph", json={
        "session_id": sid, "typology": "existenzminimum", "area_m2": 75.0, "k": 3})
    assert r1.status_code == 200, r1.text
    g1 = r1.json()["artifact"]["payload_json"]["graph_id"]
    r2 = client.post("/api/tools/retrieve_graph", json={
        "session_id": sid, "typology": "existenzminimum", "area_m2": 75.0, "k": 3, "exclude": [g1]})
    assert r2.status_code == 200, r2.text
    assert r2.json()["artifact"]["payload_json"]["graph_id"] != g1


def test_render_outline_produces_png(client):
    from render.plan2d import render_outline
    assert render_outline(footprint_m=(12.0, 7.0))[:8] == b"\x89PNG\r\n\x1a\n"
    assert render_outline(polygon_wkt="POLYGON((0 0, 12 0, 12 7, 0 7, 0 0))")[:8] == b"\x89PNG\r\n\x1a\n"


def test_pipeline_state_grounds_next_step(client):
    """The state block reports what exists/MISSING and recommends the right next tool."""
    sid = client.post("/api/chat/sessions", json={"title": "state"}).json()["id"]
    store.create_artifact(session_id=sid, type="image", source="generated", step="image",
                          blob_bytes=b"\x89PNG", ext="png", mime="image/png")
    store.create_artifact(session_id=sid, type="mesh", source="uploaded", step="mesh",
                          blob_bytes=b"glTF\x00\x00", ext="glb", mime="model/gltf-binary")
    store.create_artifact(session_id=sid, type="footprint", source="generated", step="footprint",
                          payload={"area_m2": 84.0, "shape": "rectangle"})
    store.create_artifact(session_id=sid, type="typology", source="generated", step="set_typology",
                          payload={"typology": "existenzminimum", "user_selected": True})
    block, next_tool = orch._pipeline_state(sid)
    assert next_tool == "retrieve_graph"
    assert "footprint: PRESENT" in block
    assert "CAD plan image: MISSING" in block
    assert "3D model: MISSING" in block
    assert "existenzminimum" in block


def test_mesh_first_asks_for_typology_not_image(client):
    """Mesh-first (no photo) → ask which typology to use, never demand an image."""
    sid = client.post("/api/chat/sessions", json={"title": "meshfirst"}).json()["id"]
    store.create_artifact(session_id=sid, type="mesh", source="uploaded", step="mesh",
                          blob_bytes=b"glTF\x00\x00", ext="glb", mime="model/gltf-binary")
    store.create_artifact(session_id=sid, type="footprint", source="generated", step="footprint",
                          payload={"area_m2": 84.0, "shape": "rectangle"})
    name, args = orch._deterministic_next(sid, "continue")
    assert name is None
    msg = args["message"].lower()
    assert "typology" in msg and "existenzminimum" in msg


def test_is_confirm_detector():
    assert orch._is_confirm("Confirmed — continue to the next step.")
    assert orch._is_confirm("proceed")
    assert not orch._is_confirm("regenerate the graph")
    assert not orch._is_confirm("use existenzminimum")
