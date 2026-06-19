"""Track B — classical-CV plan->3D: core functions + the mounted /api/cv endpoint.

Uses a clean synthetic schematic (black walls on white — what vectorize_plan is
designed for) so room detection is deterministic, then exercises extrude / export /
confidence / faithfulness and the live /api/cv/plan_image_to_3d route.
"""

import numpy as np
import cv2
import pytest
from fastapi.testclient import TestClient

from cv.plan_to_3d import vectorize_plan, extrude_to_3d, export_glb, confidence, faithfulness
from pipeline_bridge import load_corpus, single_floor
import main


def _schematic(path: str) -> None:
    """Two clean rooms: outer walls flush to the image edge + a full-height divider."""
    img = np.full((300, 400), 255, np.uint8)
    cv2.rectangle(img, (0, 0), (399, 299), 0, 6)   # outer walls at the edge
    cv2.line(img, (200, 6), (200, 294), 0, 6)       # divider -> 2 rooms
    cv2.imwrite(path, img)


@pytest.fixture(scope="module")
def schematic_png(tmp_path_factory):
    p = tmp_path_factory.mktemp("cv") / "schematic.png"
    _schematic(str(p))
    return str(p)


@pytest.fixture(scope="module")
def em_entry():
    return next(e for e in single_floor(load_corpus()) if "existenzminimum" in e.get("graph_id", ""))


def test_vectorize_extrude_confidence_faithfulness(schematic_png, em_entry):
    vec = vectorize_plan(schematic_png)
    assert {"rooms", "walls_mask", "n_rooms", "image_shape"} <= set(vec)
    assert vec["n_rooms"] >= 2                                  # two clean rooms detected

    scene = extrude_to_3d(vec["rooms"], scale_m_per_px=vec["scale_m_per_px"])
    glb = export_glb(scene)
    assert isinstance(glb, (bytes, bytearray)) and len(glb) > 0

    conf = confidence(vec["rooms"], entry=em_entry,
                      walls_mask=vec["walls_mask"], image_shape=vec["image_shape"])
    assert 0.0 <= conf["score"] <= 1.0
    assert isinstance(conf["fallback_suggested"], bool)

    faith = faithfulness(vec["rooms"], em_entry)
    assert 0.0 <= faith["score"] <= 1.0
    assert faith["required_total"] >= 1                         # EM graphs have required edges


def test_cv_endpoint_mounted(schematic_png):
    with TestClient(main.app) as client:
        sid = client.post("/api/chat/sessions", json={"title": "cv test"}).json()["id"]
        with open(schematic_png, "rb") as fh:
            r = client.post(
                "/api/cv/plan_image_to_3d",
                data={"session_id": sid},
                files={"plan_image": ("plan.png", fh, "image/png")},
            )
        assert r.status_code == 200, r.text
        body = r.json()
        # consistent artifact shape (store.artifact_to_dict) + persisted GLB
        assert body["artifact"]["type"] == "model3d"
        assert body["artifact"]["file_path"]
        assert body["rooms_detected"] >= 2
