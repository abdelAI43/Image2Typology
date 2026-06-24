"""Footprint extraction — mesh (or dimensions) -> Shapely polygon + envelope props.

Wraps the V1 modules (`CLAUDE/pipeline/mesh_processor.py`, `floor_slicer.py`) that V2
already reuses. Hunyuan-generated building meshes are rarely watertight, so the strict
`select_base_floor` often fails; this wrapper degrades gracefully:

    clean base floor  ->  largest sliced floor  ->  xy convex hull of the mesh

so it ALWAYS returns a footprint shape (aspect ratio + descriptor), even from a messy
mesh. Absolute area from a normalised mesh is not real-world m², so `rescale_to_area`
sets a known floor area (architect- or cadastre-supplied) while preserving the shape.

Public API
----------
footprint_from_mesh(glb_path, target_height=10.0) -> dict
footprint_from_dims(width_m, depth_m)             -> dict
rescale_to_area(footprint, area_m2)               -> dict
   (each dict: polygon, area_m2, aspect_ratio, shape, bbox, source)
"""

from __future__ import annotations

import logging
import sys
from pathlib import Path

from shapely.geometry import MultiPoint, box

# make the project root importable so `CLAUDE.pipeline.*` resolves
_PROJECT_ROOT = Path(__file__).resolve().parents[2]   # .../code
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))


def _props(polygon, source: str) -> dict:
    """Envelope properties from a Shapely polygon (area in the polygon's own units)."""
    minx, miny, maxx, maxy = polygon.bounds
    w, h = maxx - minx, maxy - miny
    aspect = max(w, h) / max(min(w, h), 1e-6)
    bbox_area = max(w * h, 1e-9)
    fill = polygon.area / bbox_area
    has_hole = bool(getattr(polygon, "interiors", []) and len(list(polygon.interiors)))
    if has_hole:
        shape = "courtyard_in_plan"
    elif fill >= 0.85:
        shape = "rectangle"
    elif fill >= 0.60:
        shape = "shallow_L"
    else:
        shape = "irregular"
    return {"polygon": polygon, "area_m2": round(float(polygon.area), 2),
            "aspect_ratio": round(float(aspect), 3), "shape": shape,
            "bbox": (round(minx, 2), round(miny, 2), round(maxx, 2), round(maxy, 2)),
            "source": source}


def _mesh_polygon(mesh):
    """Best-effort footprint polygon from a normalised mesh, with fallbacks."""
    from CLAUDE.pipeline import floor_slicer as FS
    floors = []
    try:
        floors = FS.slice_all_floors(mesh)
    except Exception:  # noqa: BLE001
        floors = []
    # 1. clean canonical base floor
    try:
        return FS.select_base_floor(floors)["polygon"], "mesh:base_floor"
    except Exception:  # noqa: BLE001
        pass
    # 2. largest single-Polygon floor section
    singles = [f for f in floors if not hasattr(f["polygon"], "geoms")]
    if singles:
        return max(singles, key=lambda f: f["area"])["polygon"], "mesh:largest_floor"
    # 3. xy convex hull of all mesh vertices (always works)
    hull = MultiPoint([(float(x), float(y)) for x, y, _ in mesh.vertices]).convex_hull
    return hull, "mesh:convex_hull"


def _load_mesh_zup(glb_path: str, target_height: float = 10.0):
    """Load a mesh as Z-up and scale to `target_height` — WITHOUT V1's extra Y→Z rotation.

    trimesh already imports glTF/GLB with the building upright in Z. V1's
    ``load_and_normalize`` then rotated Y→Z a *second* time, laying the building on its
    side, so horizontal Z-slices came out as vertical 'elevation' sections. The V3 app
    always feeds GLB here (uploads / Hunyuan output / library copies are all GLB), so we
    trust trimesh's Z-up and skip the rotation. (V1's function is left untouched so the
    V2 demo is unaffected.)
    """
    import numpy as np  # noqa: F401  (kept for parity / future axis checks)
    import trimesh

    loaded = trimesh.load(str(glb_path))
    if isinstance(loaded, trimesh.Scene):
        geoms = [g for g in loaded.geometry.values() if isinstance(g, trimesh.Trimesh)]
        if not geoms:
            raise ValueError(f"No mesh geometry in {glb_path}")
        mesh = geoms[0] if len(geoms) == 1 else trimesh.util.concatenate(geoms)
    else:
        mesh = loaded

    # Scale uniformly so the building height (Z) equals target_height (real-world m).
    sf = target_height / max(float(mesh.extents[2]), 1e-6)
    mesh.apply_scale(sf)
    c = mesh.centroid
    mesh.apply_translation([-c[0], -c[1], -mesh.bounds[0][2]])   # ground at Z=0
    return mesh


def footprint_from_mesh(glb_path: str, target_height: float = 10.0) -> dict:
    """Extract a footprint from a GLB/OBJ mesh. Area is in NORMALISED units (the mesh
    is scaled to `target_height`); use `rescale_to_area` to set a real floor area."""
    logging.disable(logging.WARNING)
    mesh = _load_mesh_zup(str(glb_path), target_height=target_height)
    polygon, source = _mesh_polygon(mesh)
    return _props(polygon, source)


def footprint_from_dims(width_m: float, depth_m: float) -> dict:
    """A clean rectangular footprint from known dimensions (the reliable path for
    typologies with no mesh — e.g. the Existenzminimum flats)."""
    return _props(box(0, 0, width_m, depth_m), "dims")


def rescale_to_area(footprint: dict, area_m2: float) -> dict:
    """Scale a footprint so its area equals `area_m2`, preserving shape + aspect."""
    poly = footprint["polygon"]
    cur = max(float(poly.area), 1e-9)
    factor = (area_m2 / cur) ** 0.5
    from shapely.affinity import scale as _scale
    scaled = _scale(poly, xfact=factor, yfact=factor, origin=(0, 0))
    out = _props(scaled, footprint["source"] + "+rescaled")
    return out


def floors_from_mesh(glb_path: str, target_height: float = 10.0, levels=None) -> list:
    """All floors sliced from a mesh — each with envelope props + height + centroid.

    Reuses V1 mesh_processor + floor_slicer. If `levels` (list of Z heights) is given,
    slices at exactly those heights (the interactive Floor Editor path); otherwise
    auto-detects floor heights (the CLAUDE_V2 behaviour: a centroid + outline per floor).
    The mesh is scaled uniformly to `target_height` metres, so the returned areas/
    dimensions are real-world metres for a correctly-set overall height.

    Returns a list (ground floor first) of dicts:
        {index, z, floor_height, area_m2, aspect_ratio, shape, bbox, centroid, polygon}
    """
    logging.disable(logging.WARNING)
    from CLAUDE.pipeline import floor_slicer as FS

    mesh = _load_mesh_zup(str(glb_path), target_height=target_height)

    raw = []
    if levels:
        for z in levels:
            fp = FS.extract_floor_polygon(mesh, float(z))
            if fp and fp.get("polygon") is not None:
                raw.append(fp)
    else:
        try:
            raw = FS.slice_all_floors(mesh)
        except Exception:  # noqa: BLE001
            raw = []

    floors = []
    for f in raw:
        poly = f.get("polygon")
        if poly is None or poly.is_empty:
            continue
        if hasattr(poly, "geoms"):                      # MultiPolygon -> largest piece
            poly = max(poly.geoms, key=lambda g: g.area)
        props = _props(poly, "mesh:floor")
        cen = f.get("centroid") or (poly.centroid.x, poly.centroid.y)
        props["z"] = round(float(f.get("height", 0.0)), 3)
        props["centroid"] = [round(float(cen[0]), 3), round(float(cen[1]), 3)]
        floors.append(props)

    if not floors:                                  # nothing sliced cleanly → hull fallback
        poly, _src = _mesh_polygon(mesh)
        if hasattr(poly, "geoms"):
            poly = max(poly.geoms, key=lambda g: g.area)
        props = _props(poly, "mesh:floor_fallback")
        props["z"] = 0.0
        props["centroid"] = [round(float(poly.centroid.x), 3), round(float(poly.centroid.y), 3)]
        floors.append(props)

    floors.sort(key=lambda fl: fl["z"])
    for i, fl in enumerate(floors):
        fl["index"] = i
        nxt = floors[i + 1]["z"] if i + 1 < len(floors) else target_height
        fl["floor_height"] = round(max(nxt - fl["z"], 0.0), 3)
    return floors


if __name__ == "__main__":
    fp = footprint_from_dims(7.7, 7.0)
    print("dims  :", {k: fp[k] for k in ("area_m2", "aspect_ratio", "shape")})
    import sys as _s
    if len(_s.argv) > 1:
        m = footprint_from_mesh(_s.argv[1])
        print("mesh  :", {k: m[k] for k in ("area_m2", "aspect_ratio", "shape", "source")})
        r = rescale_to_area(m, 120.0)
        print("rescaled to 120 m2:", {k: r[k] for k in ("area_m2", "aspect_ratio", "shape")})
