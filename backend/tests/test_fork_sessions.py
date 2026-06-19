"""Forking + session rename/delete via the real endpoints (DEMO_MODE, no network)."""

import os
os.environ["APP_DEMO_MODE"] = "true"

import pytest
from fastapi.testclient import TestClient

import app_config
app_config.DEMO_MODE = True

import main


@pytest.fixture(scope="module")
def client():
    with TestClient(main.app) as c:
        yield c


def _build_plan(client):
    sid = client.post("/api/chat/sessions", json={"title": "fork test"}).json()["id"]
    fp = client.post("/api/tools/extract_footprint",
                     json={"session_id": sid, "width_m": 7.7, "depth_m": 7.0}).json()
    g = client.post("/api/tools/retrieve_graph",
                    json={"session_id": sid, "typology": "existenzminimum",
                          "area_m2": fp["footprint"]["area_m2"],
                          "aspect_ratio": fp["footprint"]["aspect_ratio"],
                          "shape": fp["footprint"]["shape"]}).json()
    pl = client.post("/api/tools/solve_layout",
                     json={"session_id": sid, "graph_artifact_id": g["artifact"]["id"],
                           "footprint_artifact_id": fp["artifact"]["id"]}).json()
    return sid, pl["artifact"]["id"]


def test_fork_plan2d_creates_labeled_sibling(client):
    sid, plan_id = _build_plan(client)
    r = client.post("/api/fork", json={"session_id": sid, "parent_artifact_id": plan_id,
                                        "branch_label": "wide-living"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["artifact"]["type"] == "plan2d"
    assert body["artifact"]["branch_label"] == "wide-living"
    assert body["artifact"]["id"] != plan_id
    assert len(body["fork_tree"]) >= 2                 # original + fork coexist


def test_fork_unsupported_type_is_422(client):
    sid = client.post("/api/chat/sessions", json={"title": "fork bad"}).json()["id"]
    fp = client.post("/api/tools/extract_footprint",
                     json={"session_id": sid, "width_m": 7.0, "depth_m": 7.0}).json()
    r = client.post("/api/fork", json={"session_id": sid,
                                        "parent_artifact_id": fp["artifact"]["id"],
                                        "branch_label": "x"})
    assert r.status_code == 422


def test_rename_and_delete_session(client):
    sid = client.post("/api/chat/sessions", json={"title": "temp"}).json()["id"]
    r = client.patch(f"/api/chat/sessions/{sid}", json={"title": "renamed"})
    assert r.status_code == 200 and r.json()["title"] == "renamed"
    assert client.delete(f"/api/chat/sessions/{sid}").status_code == 200
    assert client.get(f"/api/chat/sessions/{sid}").status_code == 404
