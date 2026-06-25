"""Track A integration tests — pipeline tool endpoints.

Run from repo root:
    python -m pytest APP/backend/tests/test_tools.py -q

or from APP/backend/:
    python -m pytest tests/test_tools.py -q

Each test exercises one endpoint against the real pipeline functions via
FastAPI TestClient, using an isolated in-memory DB (tmp_db fixture from
conftest + local monkeypatching).

Slow tests (CLIP) are marked with @pytest.mark.slow and skipped by default
unless -m slow or --runslow is passed.
"""

from __future__ import annotations

import io
import json
import sys
from pathlib import Path

import pytest

# ── Ensure APP/backend is at the FRONT of sys.path ───────────────────────────
_BACKEND = Path(__file__).resolve().parents[1]
if str(_BACKEND) in sys.path:
    sys.path.remove(str(_BACKEND))
sys.path.insert(0, str(_BACKEND))

# ── Fixtures ──────────────────────────────────────────────────────────────────

@pytest.fixture
def tmp_db(tmp_path, monkeypatch):
    """Isolated DB + DATA_DIR for each test."""
    import app_config
    import store as _store

    monkeypatch.setattr(app_config, "DATA_DIR", tmp_path)
    monkeypatch.setattr(app_config, "DB_PATH", tmp_path / "test.db")
    monkeypatch.setattr(_store, "_engine", None)
    _store.init_db()
    yield tmp_path
    monkeypatch.setattr(_store, "_engine", None)


@pytest.fixture
def client(tmp_db):
    """TestClient wired to the real FastAPI app with isolated DB."""
    from fastapi.testclient import TestClient
    import main
    return TestClient(main.app)


@pytest.fixture
def session_id(client):
    """Create a test session and return its id."""
    resp = client.post("/api/chat/sessions", json={"title": "test"})
    assert resp.status_code == 200, resp.text
    return resp.json()["id"]


@pytest.fixture
def c2_entry():
    """Load the C2 v5 graph entry — a real corpus entry for solver tests."""
    _VENDOR = Path(__file__).resolve().parents[1] / "vendor"
    path  = _VENDOR / "graphrag" / "extractions" / "EM_V5" / "existenzminimum_c2_v5.json"
    with open(path, encoding="utf-8") as f:
        return json.load(f)


@pytest.fixture
def footprint_artifact(client, session_id):
    """Call /extract_footprint with 7.7×7.0 m dims, return the artifact dict."""
    resp = client.post(
        "/api/tools/extract_footprint",
        json={
            "session_id": session_id,
            "width_m":    7.7,
            "depth_m":    7.0,
        },
    )
    assert resp.status_code == 200, resp.text
    return resp.json()


@pytest.fixture
def graph_artifact(client, session_id):
    """Call /retrieve_graph for existenzminimum ~54 m², return artifact dict."""
    resp = client.post(
        "/api/tools/retrieve_graph",
        json={
            "session_id":   session_id,
            "typology":     "existenzminimum",
            "area_m2":      54.0,
            "bed_count":    3.5,
            "aspect_ratio": 1.1,
            "shape":        "rectangle",
            "k":            3,
        },
    )
    assert resp.status_code == 200, resp.text
    return resp.json()


@pytest.fixture
def plan_artifact(client, session_id, graph_artifact, footprint_artifact):
    """Call /solve_layout and return the plan artifact."""
    resp = client.post(
        "/api/tools/solve_layout",
        json={
            "session_id":           session_id,
            "graph_artifact_id":    graph_artifact["artifact"]["id"],
            "footprint_artifact_id": footprint_artifact["artifact"]["id"],
            "n_max": 2000,
            "seed":  42,
        },
    )
    assert resp.status_code == 200, resp.text
    return resp.json()


# ── 1. extract_footprint ──────────────────────────────────────────────────────

class TestExtractFootprint:
    def test_dims_basic(self, client, session_id):
        resp = client.post(
            "/api/tools/extract_footprint",
            json={"session_id": session_id, "width_m": 7.7, "depth_m": 7.0},
        )
        assert resp.status_code == 200, resp.text
        data = resp.json()
        assert data["footprint"]["area_m2"] == pytest.approx(7.7 * 7.0, rel=0.05)
        assert data["footprint"]["shape"] in ("rectangle", "shallow_L", "irregular")
        assert data["footprint"]["source"] == "dims"
        assert "artifact" in data
        assert data["artifact"]["type"] == "footprint"

    def test_dims_with_rescale(self, client, session_id):
        resp = client.post(
            "/api/tools/extract_footprint",
            json={"session_id": session_id, "width_m": 7.7, "depth_m": 7.0, "area_m2": 120.0},
        )
        assert resp.status_code == 200, resp.text
        data = resp.json()
        # rescaled area should be close to 120 m2
        assert data["footprint"]["area_m2"] == pytest.approx(120.0, rel=0.05)

    def test_artifact_stored_in_db(self, client, session_id, tmp_db):
        resp = client.post(
            "/api/tools/extract_footprint",
            json={"session_id": session_id, "width_m": 7.7, "depth_m": 7.0},
        )
        assert resp.status_code == 200
        art_id = resp.json()["artifact"]["id"]

        import store
        art = store.get_artifact(art_id)
        assert art is not None
        assert art.type == "footprint"
        assert art.payload_json is not None
        assert "area_m2" in art.payload_json

    def test_missing_params_returns_422(self, client, session_id):
        resp = client.post(
            "/api/tools/extract_footprint",
            json={"session_id": session_id},
        )
        assert resp.status_code == 422

    def test_unknown_session_returns_404(self, client):
        resp = client.post(
            "/api/tools/extract_footprint",
            json={"session_id": "no_such_session", "width_m": 7.0, "depth_m": 7.0},
        )
        assert resp.status_code == 404


# ── 2. classify_typology ──────────────────────────────────────────────────────

@pytest.mark.slow
class TestClassifyTypology:
    """CLIP tests — may take 30–60 s on first run (model download). Skipped by default."""

    def test_classify_basic(self, client, session_id):
        """Upload a tiny 1×1 white PNG — just verifies the endpoint runs."""
        import io as _io
        from PIL import Image as _Image
        img = _Image.new("RGB", (64, 64), color=(255, 255, 255))
        buf = _io.BytesIO()
        img.save(buf, format="JPEG")
        buf.seek(0)

        resp = client.post(
            "/api/tools/classify_typology",
            data={"session_id": session_id},
            files={"image": ("test.jpg", buf, "image/jpeg")},
        )
        assert resp.status_code == 200, resp.text
        data = resp.json()
        assert "typology" in data
        assert "confidence" in data
        assert "normalized_scores" in data
        assert data["artifact"]["type"] == "typology"


# ── 3. retrieve_graph ─────────────────────────────────────────────────────────

class TestRetrieveGraph:
    def test_existenzminimum_retrieval(self, client, session_id):
        resp = client.post(
            "/api/tools/retrieve_graph",
            json={
                "session_id":   session_id,
                "typology":     "existenzminimum",
                "area_m2":      54.0,
                "bed_count":    3.5,
                "aspect_ratio": 1.1,
                "shape":        "rectangle",
                "k":            3,
            },
        )
        assert resp.status_code == 200, resp.text
        data = resp.json()
        assert "artifact" in data
        assert data["artifact"]["type"] == "graph"
        assert "results" in data
        assert len(data["results"]) >= 1
        top = data["results"][0]
        assert "graph_id" in top
        assert "score" in top
        assert "explanation" in top
        assert top["score"] > 0

    def test_graph_artifact_has_entry(self, client, session_id):
        resp = client.post(
            "/api/tools/retrieve_graph",
            json={"session_id": session_id, "typology": "existenzminimum",
                  "area_m2": 54.0, "k": 1},
        )
        assert resp.status_code == 200
        art_id = resp.json()["artifact"]["id"]
        import store
        art = store.get_artifact(art_id)
        assert art.payload_json is not None
        assert "entry" in art.payload_json
        assert "score" in art.payload_json
        assert art.payload_json["entry"].get("graph_id") is not None

    def test_unknown_typology_returns_404(self, client, session_id):
        resp = client.post(
            "/api/tools/retrieve_graph",
            json={"session_id": session_id, "typology": "martian_dome",
                  "area_m2": 54.0},
        )
        assert resp.status_code == 404

    def test_haussmannian_retrieval(self, client, session_id):
        resp = client.post(
            "/api/tools/retrieve_graph",
            json={
                "session_id":   session_id,
                "typology":     "haussmannian",
                "area_m2":      180.0,
                "aspect_ratio": 1.4,
                "shape":        "rectangle",
                "k":            1,
            },
        )
        assert resp.status_code == 200, resp.text
        data = resp.json()
        assert len(data["results"]) >= 1
        assert "haussmannian" in data["results"][0]["graph_id"].lower()


# ── 4. solve_layout ───────────────────────────────────────────────────────────

class TestSolveLayout:
    def test_solve_basic(self, client, session_id, graph_artifact, footprint_artifact):
        resp = client.post(
            "/api/tools/solve_layout",
            json={
                "session_id":            session_id,
                "graph_artifact_id":     graph_artifact["artifact"]["id"],
                "footprint_artifact_id": footprint_artifact["artifact"]["id"],
                "n_max": 2000,
                "seed":  42,
            },
        )
        assert resp.status_code == 200, resp.text
        data = resp.json()
        assert "artifact" in data
        assert data["artifact"]["type"] == "plan2d"
        assert "rooms_m" in data
        assert len(data["rooms_m"]) > 0
        assert "footprint_m" in data
        assert "mode" in data
        assert data["mode"] in ("exact", "structure_ok", "best_effort", "infeasible_min_width")

    def test_plan_artifact_stored(self, client, session_id, graph_artifact, footprint_artifact):
        resp = client.post(
            "/api/tools/solve_layout",
            json={
                "session_id":            session_id,
                "graph_artifact_id":     graph_artifact["artifact"]["id"],
                "footprint_artifact_id": footprint_artifact["artifact"]["id"],
                "n_max": 500,
            },
        )
        assert resp.status_code == 200
        art_id = resp.json()["artifact"]["id"]
        import store
        art = store.get_artifact(art_id)
        assert art is not None
        assert art.type == "plan2d"
        pj = art.payload_json
        assert "rooms_m" in pj
        assert "footprint_m" in pj
        assert "mode" in pj

    def test_rooms_m_format(self, client, session_id, graph_artifact, footprint_artifact):
        """rooms_m values must be 4-element lists: [x0, y0, w, l]."""
        resp = client.post(
            "/api/tools/solve_layout",
            json={
                "session_id":            session_id,
                "graph_artifact_id":     graph_artifact["artifact"]["id"],
                "footprint_artifact_id": footprint_artifact["artifact"]["id"],
                "n_max": 500,
            },
        )
        assert resp.status_code == 200
        rooms_m = resp.json()["rooms_m"]
        for rid, rect in rooms_m.items():
            assert isinstance(rect, list) and len(rect) == 4, \
                f"Room {rid}: expected [x0,y0,w,l], got {rect}"
            x0, y0, w, l = rect
            assert w > 0 and l > 0, f"Room {rid}: zero-size room"


# ── 5. render_plan_2d ─────────────────────────────────────────────────────────

class TestRenderPlan2d:
    def test_render_produces_png(self, client, session_id, plan_artifact, graph_artifact, tmp_db):
        resp = client.post(
            "/api/tools/render_plan_2d",
            json={
                "session_id":        session_id,
                "plan_artifact_id":  plan_artifact["artifact"]["id"],
                "graph_artifact_id": graph_artifact["artifact"]["id"],
                "dpi":               72,
            },
        )
        assert resp.status_code == 200, resp.text
        data = resp.json()
        art = data["artifact"]
        assert art["type"] == "image"
        assert art["mime"] == "image/png"
        assert art["file_path"] is not None

        # Verify file is on disk and is a valid PNG
        import app_config
        png_path = app_config.DATA_DIR / art["file_path"]
        assert png_path.exists(), f"PNG not on disk: {png_path}"
        assert png_path.stat().st_size > 1000, "PNG suspiciously small"
        assert png_path.read_bytes()[:4] == b"\x89PNG", "Not a valid PNG header"

    def test_render_artifact_stored(self, client, session_id, plan_artifact, graph_artifact):
        resp = client.post(
            "/api/tools/render_plan_2d",
            json={
                "session_id":        session_id,
                "plan_artifact_id":  plan_artifact["artifact"]["id"],
                "graph_artifact_id": graph_artifact["artifact"]["id"],
            },
        )
        assert resp.status_code == 200
        art_id = resp.json()["artifact"]["id"]
        import store
        art = store.get_artifact(art_id)
        assert art is not None
        assert art.type == "image"
        assert art.file_hash is not None


# ── 6. build_3d_from_solver ───────────────────────────────────────────────────

class TestBuild3dFromSolver:
    def test_build_3d_produces_glb(self, client, session_id, plan_artifact, graph_artifact, tmp_db):
        resp = client.post(
            "/api/tools/build_3d_from_solver",
            json={
                "session_id":        session_id,
                "plan_artifact_id":  plan_artifact["artifact"]["id"],
                "graph_artifact_id": graph_artifact["artifact"]["id"],
                "floor_height_m":    2.7,
            },
        )
        assert resp.status_code == 200, resp.text
        data = resp.json()
        art = data["artifact"]
        assert art["type"] == "model3d"
        assert art["mime"] == "model/gltf-binary"
        assert art["file_path"] is not None
        assert data["cell_count"] > 0

    def test_glb_file_on_disk(self, client, session_id, plan_artifact, graph_artifact, tmp_db):
        resp = client.post(
            "/api/tools/build_3d_from_solver",
            json={
                "session_id":        session_id,
                "plan_artifact_id":  plan_artifact["artifact"]["id"],
                "graph_artifact_id": graph_artifact["artifact"]["id"],
            },
        )
        assert resp.status_code == 200
        art = resp.json()["artifact"]
        import app_config
        glb_path = app_config.DATA_DIR / art["file_path"]
        assert glb_path.exists(), f"GLB not on disk: {glb_path}"
        # GLB magic bytes: 0x46546C67 ("glTF")
        magic = glb_path.read_bytes()[:4]
        assert magic == b"glTF", f"Not a valid GLB file (magic={magic!r})"

    def test_3d_artifact_stored(self, client, session_id, plan_artifact, graph_artifact):
        resp = client.post(
            "/api/tools/build_3d_from_solver",
            json={
                "session_id":        session_id,
                "plan_artifact_id":  plan_artifact["artifact"]["id"],
                "graph_artifact_id": graph_artifact["artifact"]["id"],
            },
        )
        assert resp.status_code == 200
        art_id = resp.json()["artifact"]["id"]
        import store
        art = store.get_artifact(art_id)
        assert art is not None
        assert art.type == "model3d"
        assert art.payload_json["cell_count"] > 0


# ── Slow-marker config ────────────────────────────────────────────────────────

def pytest_configure(config):
    config.addinivalue_line("markers", "slow: mark test as slow (CLIP model load)")
