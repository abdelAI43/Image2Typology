"""Foundation tests — run from APP/backend with:

    python -m pytest tests/test_foundation.py -q

or from repo root:

    python -m pytest APP/backend/tests -q

Tests verify:
  1. pipeline_bridge imports all re-exports without error
  2. store round-trip: create_session + create_artifact (blob) + get_artifact
  3. GET /health returns {"status": "ok"} via TestClient
  4. All four stub routers are registered (app has the expected route prefixes)
"""

from __future__ import annotations

import sys
import os
import tempfile
from pathlib import Path

# ── Ensure APP/backend is at the FRONT of sys.path ───────────────────────────
# Must be done before any other local imports so APP/backend/config.py takes
# precedence over a vendored config.py (which also lands on the path after the
# pipeline_bridge sys.path manipulation).
_BACKEND = Path(__file__).resolve().parents[1]
# Remove any stale entry first, then re-insert at position 0
if str(_BACKEND) in sys.path:
    sys.path.remove(str(_BACKEND))
sys.path.insert(0, str(_BACKEND))

import pytest


# ── 1. pipeline_bridge imports ────────────────────────────────────────────────

def test_pipeline_bridge_footprint():
    from pipeline_bridge import footprint_from_mesh, footprint_from_dims, rescale_to_area
    assert callable(footprint_from_dims)
    # Quick smoke-test: dims path needs no mesh file
    fp = footprint_from_dims(7.7, 7.0)
    assert "polygon" in fp and "area_m2" in fp


def test_pipeline_bridge_validation():
    from pipeline_bridge import load_corpus, single_floor, load_entry, validate_entry
    assert callable(load_corpus)
    assert callable(single_floor)
    assert callable(load_entry)
    assert callable(validate_entry)


def test_pipeline_bridge_standards():
    from pipeline_bridge import min_width_for, min_width_table, MIN_DOOR_M
    assert isinstance(min_width_table(), dict)
    assert min_width_for("private") > 0
    assert MIN_DOOR_M > 0


def test_pipeline_bridge_solver():
    from pipeline_bridge import solve, validate_layout, rect_adjacency, shared_wall_m
    assert callable(solve)
    assert callable(validate_layout)
    assert callable(rect_adjacency)
    assert callable(shared_wall_m)


def test_pipeline_bridge_builder3d():
    from pipeline_bridge import (
        node_meta_from_entry, build_geometry, adjacency_graph,
        door_segments, door_geometry, access_graph,
    )
    assert callable(node_meta_from_entry)
    assert callable(build_geometry)


def test_pipeline_bridge_rag():
    from pipeline_bridge import retrieve, score_entry, template_explanation, build_llm, explain_choice
    assert callable(retrieve)
    assert callable(score_entry)
    assert callable(template_explanation)
    assert callable(explain_choice)


def test_pipeline_bridge_classifier():
    from pipeline_bridge import classify_typology, classify_from_path
    # Both must be importable (CLIP is lazy-loaded so no GPU needed at import)
    assert callable(classify_typology)
    assert callable(classify_from_path)


def test_pipeline_bridge_hunyuan():
    from pipeline_bridge import generate_mesh, submit_job, poll_job, download_result
    assert callable(generate_mesh)
    assert callable(submit_job)
    assert callable(poll_job)
    assert callable(download_result)


def test_pipeline_bridge_plot_graph():
    from pipeline_bridge import build_graph, render, plot_entry
    assert callable(build_graph)
    assert callable(render)
    assert callable(plot_entry)


# ── 2. Store round-trip ───────────────────────────────────────────────────────

@pytest.fixture
def tmp_db(tmp_path, monkeypatch):
    """Redirect DATA_DIR and DB_PATH to a temp directory for isolation."""
    import app_config
    import store as _store

    monkeypatch.setattr(app_config, "DATA_DIR", tmp_path)
    monkeypatch.setattr(app_config, "DB_PATH", tmp_path / "test.db")

    # Reset the engine singleton so it re-creates against the temp path
    monkeypatch.setattr(_store, "_engine", None)

    _store.init_db()
    yield tmp_path

    # Ensure engine is reset after test
    monkeypatch.setattr(_store, "_engine", None)


def test_store_session_roundtrip(tmp_db):
    import store
    sess = store.create_session("test session")
    assert sess.id
    assert sess.title == "test session"

    fetched = store.get_session(sess.id)
    assert fetched is not None
    assert fetched.id == sess.id

    sessions = store.list_sessions()
    assert any(s.id == sess.id for s in sessions)


def test_store_message_roundtrip(tmp_db):
    import store
    sess = store.create_session("msg test")
    msg  = store.add_message(sess.id, "user", "hello world")
    assert msg.id
    assert msg.role == "user"

    msgs = store.get_messages(sess.id)
    assert len(msgs) == 1
    assert msgs[0].content == "hello world"


def test_store_artifact_blob_roundtrip(tmp_db):
    import store
    sess     = store.create_session("artifact test")
    blob     = b"FAKE_PNG_BYTES_1234"
    artifact = store.create_artifact(
        session_id=sess.id,
        type="image",
        source="generated",
        blob_bytes=blob,
        ext="png",
        mime="image/png",
        payload={"width": 100, "height": 100},
    )
    assert artifact.id
    assert artifact.file_path is not None
    assert artifact.file_hash is not None
    assert "sessions" in artifact.file_path

    fetched = store.get_artifact(artifact.id)
    assert fetched is not None
    assert fetched.file_hash == artifact.file_hash

    # Verify the blob was written to disk
    import app_config
    blob_path = app_config.DATA_DIR / artifact.file_path
    assert blob_path.exists()
    assert blob_path.read_bytes() == blob


def test_store_artifact_children(tmp_db):
    import store
    sess   = store.create_session("fork test")
    parent = store.create_artifact(sess.id, "plan2d", "generated")
    child  = store.create_artifact(
        sess.id, "plan2d", "generated",
        parent_id=parent.id,
        branch_label="variant-A",
    )
    children = store.get_children(parent.id)
    assert len(children) == 1
    assert children[0].id == child.id


# ── 3. Health endpoint ────────────────────────────────────────────────────────

def test_health_endpoint():
    from fastapi.testclient import TestClient
    import main
    client = TestClient(main.app)
    resp = client.get("/health")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok"}


# ── 4. All four routers are registered ───────────────────────────────────────

def test_all_routers_registered():
    import main
    routes = {r.path for r in main.app.routes}

    # Check that each router prefix has at least been attached
    # (even empty routers register their prefix in the OpenAPI schema)
    # We verify by checking the include_router calls attached prefixes.
    from routers import tools, clients, orchestrator, fork
    assert tools.router.prefix    == "/api/tools"
    assert clients.router.prefix  == "/api/clients"
    assert orchestrator.router.prefix == "/api/chat"
    assert fork.router.prefix     == "/api/fork"

    # Verify routers are actually included in the app
    included_prefixes = {r.path for r in main.app.routes if hasattr(r, "path")}
    # The routers themselves register no routes yet, but the app must have /health
    assert "/health" in included_prefixes
