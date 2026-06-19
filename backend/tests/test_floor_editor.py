"""Floor Editor endpoints — slice_mesh + select_floor on the repo's test mesh."""

import os
os.environ["APP_DEMO_MODE"] = "true"

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import app_config
app_config.DEMO_MODE = True

import main
import store

_REPO = Path(__file__).resolve().parents[3]            # .../code
_MESH = _REPO / "CLAUDE_V2" / "data" / "meshes" / "haussmannian" / "hauss001.glb"  # real test mesh


@pytest.fixture(scope="module")
def client():
    with TestClient(main.app) as c:
        yield c


@pytest.fixture
def mesh_session(client):
    sid = client.post("/api/chat/sessions", json={"title": "floor editor"}).json()["id"]
    art = store.create_artifact(
        session_id=sid, type="mesh", source="uploaded", step="mesh",
        blob_bytes=_MESH.read_bytes(), ext="glb", mime="model/gltf-binary",
    )
    return sid, art.id


@pytest.mark.skipif(not _MESH.exists(), reason="test mesh textured_mesh.glb not present")
def test_slice_mesh_then_select_floor(client, mesh_session):
    sid, mesh_id = mesh_session

    r = client.post("/api/tools/slice_mesh", json={
        "session_id": sid, "mesh_artifact_id": mesh_id, "target_height_m": 10.0,
    })
    assert r.status_code == 200, r.text
    floors = r.json()["floors"]
    assert isinstance(floors, list) and len(floors) >= 1     # fallback guarantees >=1
    f0 = floors[0]
    assert {"index", "z_m", "floor_height_m", "area_m2", "aspect_ratio",
            "shape", "polygon_wkt", "centroid"} <= set(f0)
    assert f0["polygon_wkt"]

    s = client.post("/api/tools/select_floor", json={
        "session_id": sid, "mesh_artifact_id": mesh_id,
        "polygon_wkt": f0["polygon_wkt"], "area_m2": f0["area_m2"],
        "aspect_ratio": f0["aspect_ratio"], "shape": f0["shape"],
        "floor_config": {"target_height_m": 10.0, "n_floors": len(floors), "selected_index": 0},
    })
    assert s.status_code == 200, s.text
    art = s.json()["artifact"]
    assert art["type"] == "footprint"
    assert art["payload_json"]["source"] == "mesh+floor_editor"
    assert art["payload_json"]["polygon_wkt"]
