"""End-to-end integration test for the chat orchestrator (DEMO_MODE, no network).

Drives POST /api/chat turn-by-turn through the deterministic planner and asserts
each turn produces the expected artifact and persists the full chain. Proves the
orchestrator → tools → pipeline wiring works without DeepSeek or external APIs.
"""

import os
os.environ["APP_DEMO_MODE"] = "true"   # skip DeepSeek + external APIs → deterministic planner

import json

import pytest
from fastapi.testclient import TestClient

import app_config
app_config.DEMO_MODE = True             # module constant is read at import time; force it

import main
import store


def _events(resp_text: str) -> list[dict]:
    out = []
    for line in resp_text.splitlines():
        line = line.strip()
        if line.startswith("data:"):
            out.append(json.loads(line[len("data:"):].strip()))
    return out


def _drive(client, sid, message):
    r = client.post("/api/chat", json={"session_id": sid, "message": message})
    assert r.status_code == 200, r.text
    return _events(r.text)


def _result_artifact(evs):
    res = [e for e in evs if e["type"] == "tool_result"]
    return res[0]["artifact"] if res else None


@pytest.fixture(scope="module")
def client():
    with TestClient(main.app) as c:
        yield c


def test_chat_drives_pipeline_existenzminimum(client):
    # Create a session
    r = client.post("/api/chat/sessions", json={"title": "EM integration"})
    assert r.status_code == 200, r.text
    sid = r.json()["id"]

    # Seed a typology (stands in for manual override / CLIP — keeps the test offline)
    store.create_artifact(
        session_id=sid, type="typology", source="generated", step="classify",
        payload={"typology": "existenzminimum"},
    )

    # 1. footprint from dims
    art = _result_artifact(_drive(client, sid, "extract footprint 7.7 x 7"))
    assert art and art["type"] == "footprint"

    # 2. retrieve graph
    art = _result_artifact(_drive(client, sid, "retrieve the typology graph"))
    assert art and art["type"] == "graph"

    # 3. solve layout
    art = _result_artifact(_drive(client, sid, "solve the layout"))
    assert art and art["type"] == "plan2d"

    # 4. render the labeled 2D plan (matplotlib) — comes right after solving
    art = _result_artifact(_drive(client, sid, "show the 2D plan"))
    assert art and art["type"] == "image" and art["step"] == "render"

    # 5. render CAD image (Nano Banana Pro — cached fallback under DEMO_MODE)
    art = _result_artifact(_drive(client, sid, "render the CAD plan"))
    assert art and art["type"] == "cad_image"

    # 6. build 3D
    art = _result_artifact(_drive(client, sid, "build the 3D model"))
    assert art and art["type"] == "model3d"

    # Full chain persisted + reloadable
    arts = client.get(f"/api/chat/sessions/{sid}/artifacts").json()
    types = {a["type"] for a in arts}
    assert {"typology", "footprint", "graph", "plan2d", "cad_image", "model3d"} <= types, types

    # Messages persisted (user + tool + assistant turns)
    msgs = client.get(f"/api/chat/sessions/{sid}/messages").json()
    roles = {m["role"] for m in msgs}
    assert {"user", "tool", "assistant"} <= roles, roles
