"""Asset library: content-hash de-duplication, attach-reuse, and mesh enrichment."""

import os
os.environ["APP_DEMO_MODE"] = "true"

import pytest
from fastapi.testclient import TestClient

import app_config
app_config.DEMO_MODE = True

import main
import store


@pytest.fixture(scope="module")
def client():
    with TestClient(main.app) as c:
        yield c


def test_library_dedupes_by_content_hash(client):
    """The same file used in two sessions appears ONCE in the library."""
    s1 = client.post("/api/chat/sessions", json={"title": "L1"}).json()["id"]
    s2 = client.post("/api/chat/sessions", json={"title": "L2"}).json()["id"]
    same = b"\x89PNG\r\n\x1a\n duplicate-asset-bytes"
    a1 = store.create_artifact(session_id=s1, type="image", source="generated", step="image",
                               blob_bytes=same, ext="png", mime="image/png")
    a2 = store.create_artifact(session_id=s2, type="image", source="uploaded", step="image",
                               blob_bytes=same, ext="png", mime="image/png")
    assert a1.file_hash == a2.file_hash

    assets = client.get("/api/assets").json()["assets"]
    matching = [x for x in assets if x.get("file_hash") == a1.file_hash]
    assert len(matching) == 1


def test_identical_meshes_collapse_but_distinct_ones_each_show(client):
    """Byte-identical meshes (re-uploads / library re-attaches across sessions) collapse
    to ONE tile, so the library never fills with duplicates — but a genuinely different
    mesh (distinct bytes → distinct hash) always gets its own tile."""
    s1 = client.post("/api/chat/sessions", json={"title": "MA"}).json()["id"]
    s2 = client.post("/api/chat/sessions", json={"title": "MB"}).json()["id"]
    same = b"glTF identical-mesh-bytes-across-two-sessions"
    diff = b"glTF a genuinely different generated mesh"
    store.create_artifact(session_id=s1, type="mesh", source="uploaded", step="mesh",
                          blob_bytes=same, ext="glb", mime="model/gltf-binary")
    store.create_artifact(session_id=s2, type="mesh", source="uploaded", step="mesh",
                          blob_bytes=same, ext="glb", mime="model/gltf-binary")
    gen = store.create_artifact(session_id=s2, type="mesh", source="generated", step="mesh",
                                blob_bytes=diff, ext="glb", mime="model/gltf-binary")

    assets = client.get("/api/assets").json()["assets"]
    import hashlib
    same_h = hashlib.sha256(same).hexdigest()
    diff_h = hashlib.sha256(diff).hexdigest()
    assert len([a for a in assets if a.get("file_hash") == same_h]) == 1   # duplicates collapse
    assert gen.file_hash == diff_h
    assert len([a for a in assets if a.get("file_hash") == diff_h]) == 1   # distinct mesh shows


def test_attach_reuses_existing_same_content(client):
    """Re-attaching the same asset into a session does not create a duplicate."""
    src_sess = client.post("/api/chat/sessions", json={"title": "src"}).json()["id"]
    art = store.create_artifact(session_id=src_sess, type="mesh", source="uploaded", step="mesh",
                                blob_bytes=b"glTF duplicate mesh", ext="glb", mime="model/gltf-binary")
    dst = client.post("/api/chat/sessions", json={"title": "dst"}).json()["id"]
    first = client.post("/api/assets/attach", json={"session_id": dst, "artifact_id": art.id}).json()["artifact"]
    second = client.post("/api/assets/attach", json={"session_id": dst, "artifact_id": art.id}).json()["artifact"]
    assert first["id"] == second["id"]
    meshes = [a for a in store.list_artifacts(dst) if a.type == "mesh"]
    assert len(meshes) == 1


def test_mesh_asset_has_label_and_source_image_thumbnail(client):
    """A generated mesh shows its filename as label + its source image as thumbnail."""
    sid = client.post("/api/chat/sessions", json={"title": "mlib"}).json()["id"]
    img = store.create_artifact(session_id=sid, type="image", source="generated", step="image",
                                blob_bytes=b"\x89PNG source img", ext="png", mime="image/png")
    store.create_artifact(session_id=sid, type="mesh", source="generated", step="mesh",
                          parent_id=img.id, blob_bytes=b"glTF tower mesh", ext="glb",
                          mime="model/gltf-binary", payload={"filename": "tower.glb"})

    assets = client.get("/api/assets").json()["assets"]
    mesh_asset = next(a for a in assets if a.get("label") == "tower.glb")
    assert mesh_asset["thumbnail"] == img.file_path
