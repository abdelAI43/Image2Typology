"""cv/plan_to_3d.py — Track B: Classical CV floor-plan → 3D mesh + topology faithfulness.

Pipeline:
  1. vectorize_plan(png_path)  → rooms (Shapely polygons), wall mask, meta
  2. extrude_to_3d(rooms, ...)  → trimesh.Scene (GLB bytes via .export())
  3. faithfulness(rooms, entry) → {score ∈ [0,1], required_present, forbidden_absent, detail}
  4. confidence(rooms, entry)   → float + fallback_suggested flag

Design decisions / limitations (reported honestly):
  - Wall detection: threshold → morphological closing → invert → connected-components
    (flood-fill blobs). Works reliably on clean schematic PNGs (thin black walls on white).
    Fails on greyscale, textured, or photographic plans → fallback_suggested=True.
  - Room labelling: recovered rooms have no semantic labels. Faithfulness is scored purely
    on graph *structure* (edge count overlap, forbidden-edge absence), not on
    function-to-node mapping. This is documented as a known limitation.
  - 3D extrusion: each room polygon is extruded to a flat slab (floor + ceiling + walls).
    Door openings are not cut. Output is a trimesh.Scene.
"""

from __future__ import annotations

import io
import json
import math
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import cv2
import networkx as nx
import numpy as np
import trimesh
from shapely.geometry import MultiPolygon, Polygon
from shapely.ops import unary_union

# ── Constants ─────────────────────────────────────────────────────────────────

_DEFAULT_WALL_HEIGHT_M   = 2.7
_DEFAULT_SCALE_M_PER_PX  = 0.05   # 1 px = 5 cm — typical schematic PNG at ~20 px/m
_MIN_ROOM_AREA_PX        = 400    # discard blobs smaller than this (noise)
_MIN_ROOM_AREA_M2        = 1.0    # post-scale sanity floor
_ADJACENCY_SHARE_M       = 0.20   # two rooms are adjacent if shared boundary ≥ 20 cm
_CONTOUR_APPROX_EPS      = 0.02   # Douglas-Peucker epsilon as fraction of perimeter


# ─────────────────────────────────────────────────────────────────────────────
# 1. vectorize_plan
# ─────────────────────────────────────────────────────────────────────────────

def vectorize_plan(
    png_path: str | Path,
    *,
    wall_thickness_px: int = 5,
    min_room_area_px: int  = _MIN_ROOM_AREA_PX,
) -> Dict[str, Any]:
    """Detect room regions from a clean schematic floor-plan PNG.

    Parameters
    ----------
    png_path : path to a PNG/JPG floor-plan image (black walls on white background).
    wall_thickness_px : structuring element size for morphological operations.
    min_room_area_px : blobs below this area (px²) are treated as noise.

    Returns
    -------
    dict with keys:
      rooms         : list of Shapely Polygon objects (pixel coordinates)
      walls_mask    : H×W uint8 numpy array (255 = wall pixel)
      scale_m_per_px: float (default _DEFAULT_SCALE_M_PER_PX; overridden by caller)
      n_rooms       : int
      n_walls_px    : int (wall pixel count)
      image_shape   : (H, W)
      warnings      : list[str]
    """
    png_path = Path(png_path)
    if not png_path.exists():
        raise FileNotFoundError(f"vectorize_plan: file not found: {png_path}")

    # ── Load ──────────────────────────────────────────────────────────────────
    img_bgr  = cv2.imread(str(png_path))
    if img_bgr is None:
        raise ValueError(f"vectorize_plan: cv2 could not read: {png_path}")
    gray = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2GRAY)

    # ── Wall detection: Otsu threshold → binary wall mask ─────────────────────
    _, binary = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)

    # Morphological closing to connect slightly broken wall lines
    kernel       = cv2.getStructuringElement(
        cv2.MORPH_RECT, (wall_thickness_px, wall_thickness_px)
    )
    walls_closed = cv2.morphologyEx(binary, cv2.MORPH_CLOSE, kernel)

    # ── Room detection: invert walls → connected-component blobs ──────────────
    room_mask = cv2.bitwise_not(walls_closed)

    # Remove image border (border is outside the plan — not a room)
    border = wall_thickness_px + 2
    room_mask[:border, :]  = 0
    room_mask[-border:, :] = 0
    room_mask[:, :border]  = 0
    room_mask[:, -border:] = 0

    n_labels, label_img, stats, _ = cv2.connectedComponentsWithStats(
        room_mask, connectivity=8
    )

    rooms: List[Polygon] = []
    warnings_out: List[str] = []

    for lbl in range(1, n_labels):   # skip label 0 = background
        area_px = int(stats[lbl, cv2.CC_STAT_AREA])
        if area_px < min_room_area_px:
            continue

        # Extract contour of this component
        component_mask = (label_img == lbl).astype(np.uint8) * 255
        contours, _    = cv2.findContours(
            component_mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE
        )
        if not contours:
            continue

        cnt    = max(contours, key=cv2.contourArea)
        eps    = _CONTOUR_APPROX_EPS * cv2.arcLength(cnt, closed=True)
        approx = cv2.approxPolyDP(cnt, eps, closed=True)

        pts = approx.squeeze(axis=1)   # (N, 2) in (x, y) pixel order
        if len(pts) < 3:
            warnings_out.append(
                f"Component label={lbl} produced a degenerate polygon ({len(pts)} pts); skipped."
            )
            continue

        poly = Polygon(pts.tolist())
        if not poly.is_valid:
            poly = poly.buffer(0)      # repair self-intersections
        if poly.is_empty or poly.area < 1.0:
            continue

        # Handle MultiPolygon from buffer(0) repair — keep largest piece
        if isinstance(poly, MultiPolygon):
            poly = max(poly.geoms, key=lambda p: p.area)

        rooms.append(poly)

    if not rooms:
        warnings_out.append(
            "No room polygons recovered. The image may not be a clean schematic "
            "(black walls on white). Fallback to solver recommended."
        )

    return {
        "rooms":          rooms,
        "walls_mask":     walls_closed,
        "scale_m_per_px": _DEFAULT_SCALE_M_PER_PX,
        "n_rooms":        len(rooms),
        "n_walls_px":     int(np.sum(walls_closed > 0)),
        "image_shape":    gray.shape,       # (H, W)
        "warnings":       warnings_out,
    }


# ─────────────────────────────────────────────────────────────────────────────
# 2. extrude_to_3d
# ─────────────────────────────────────────────────────────────────────────────

def _polygon_to_mesh(poly: Polygon, z_bottom: float, z_top: float) -> trimesh.Trimesh:
    """Extrude a single flat Shapely Polygon between z_bottom and z_top.

    Returns a closed trimesh.Trimesh (floor slab + ceiling slab + side walls).
    """
    coords = np.array(poly.exterior.coords[:-1])   # (N, 2) — drop closing point
    n      = len(coords)

    # ── Floor (z_bottom) and ceiling (z_top) caps via fan triangulation ───────
    # Use a simple ear-clipping approximation: fan from centroid.
    cx, cy   = float(poly.centroid.x), float(poly.centroid.y)
    center2d = np.array([cx, cy])

    floor_verts  = np.hstack([coords, np.full((n, 1), z_bottom)])
    ceil_verts   = np.hstack([coords, np.full((n, 1), z_top)])
    center_floor = np.array([cx, cy, z_bottom])
    center_ceil  = np.array([cx, cy, z_top])

    vertices: List[np.ndarray] = []
    faces:    List[Tuple[int, int, int]] = []

    # Floor — fan from center_floor (outward normal = -z, so winding reversed)
    base_f = 0
    vertices.append(center_floor)                     # index 0
    for i in range(n):
        vertices.append(floor_verts[i])               # indices 1..n
    for i in range(n):
        # Winding: centre, next, curr → normal = -Z
        j = (i + 1) % n
        faces.append((base_f, base_f + j + 1, base_f + i + 1))

    # Ceiling — fan from center_ceil (outward normal = +z)
    base_c = len(vertices)
    vertices.append(center_ceil)
    for i in range(n):
        vertices.append(ceil_verts[i])
    for i in range(n):
        j = (i + 1) % n
        faces.append((base_c, base_c + i + 1, base_c + j + 1))

    # Side walls — quad per edge → 2 triangles
    base_s = len(vertices)
    # Add floor ring + ceil ring
    for i in range(n):
        vertices.append(floor_verts[i])   # base_s + i
    for i in range(n):
        vertices.append(ceil_verts[i])    # base_s + n + i
    for i in range(n):
        j     = (i + 1) % n
        bf, bc = base_s + i, base_s + j
        tc, tf = base_s + n + j, base_s + n + i
        # Two triangles per quad, outward winding
        faces.append((bf, bc, tf))
        faces.append((bc, tc, tf))

    verts_arr = np.array(vertices, dtype=np.float64)
    faces_arr = np.array(faces,    dtype=np.int32)

    mesh = trimesh.Trimesh(vertices=verts_arr, faces=faces_arr, process=True)
    return mesh


def extrude_to_3d(
    rooms: List[Polygon],
    *,
    wall_height_m: float = _DEFAULT_WALL_HEIGHT_M,
    scale_m_per_px: float = _DEFAULT_SCALE_M_PER_PX,
    floor_z_m: float = 0.0,
) -> trimesh.Scene:
    """Extrude a list of Shapely Polygon (pixel coords) into a 3D trimesh.Scene.

    Each polygon is scaled by scale_m_per_px before extrusion.
    Returns a trimesh.Scene. Export GLB bytes with scene.export(file_type='glb').

    If rooms is empty returns an empty Scene.
    """
    scene = trimesh.Scene()
    if not rooms:
        return scene

    z_bottom = floor_z_m
    z_top    = floor_z_m + wall_height_m

    for idx, poly in enumerate(rooms):
        # Scale polygon from pixel to metres
        scaled_coords = [
            (x * scale_m_per_px, y * scale_m_per_px)
            for x, y in poly.exterior.coords[:-1]
        ]
        if len(scaled_coords) < 3:
            continue
        scaled_poly = Polygon(scaled_coords)
        if not scaled_poly.is_valid or scaled_poly.is_empty or scaled_poly.area < _MIN_ROOM_AREA_M2:
            continue

        mesh = _polygon_to_mesh(scaled_poly, z_bottom, z_top)
        scene.add_geometry(mesh, node_name=f"room_{idx:03d}")

    return scene


def export_glb(scene: trimesh.Scene) -> bytes:
    """Export a trimesh.Scene to GLB bytes."""
    buf = io.BytesIO()
    scene.export(buf, file_type="glb")
    return buf.getvalue()


# ─────────────────────────────────────────────────────────────────────────────
# 3. faithfulness
# ─────────────────────────────────────────────────────────────────────────────

def _build_adjacency_graph(rooms: List[Polygon], share_threshold_m: float, scale_m_per_px: float) -> nx.Graph:
    """Build a NetworkX graph from rooms: edge iff shared boundary ≥ share_threshold_m."""
    G = nx.Graph()
    for i in range(len(rooms)):
        G.add_node(i)
    for i in range(len(rooms)):
        for j in range(i + 1, len(rooms)):
            ri = rooms[i]
            rj = rooms[j]
            # Shared boundary length in pixel space
            try:
                shared_px = ri.boundary.intersection(rj.boundary).length
            except Exception:
                shared_px = 0.0
            shared_m = shared_px * scale_m_per_px
            if shared_m >= share_threshold_m:
                G.add_edge(i, j, shared_m=shared_m)
    return G


def faithfulness(
    recovered_rooms: List[Polygon],
    entry: Dict[str, Any],
    *,
    scale_m_per_px: float = _DEFAULT_SCALE_M_PER_PX,
    share_threshold_m: float = _ADJACENCY_SHARE_M,
) -> Dict[str, Any]:
    """Measure structural faithfulness of recovered rooms vs a typology graph entry.

    Scoring approach (label-free):
      - Build an adjacency graph G_rec from recovered room polygons.
      - Count required_edges = edges in entry['edges'] where strength == 'required'.
      - Count forbidden_pairs from entry['topology_signature']['forbidden_adjacencies'].
      - Edge density ratio: e_rec / e_expected (clipped to [0,1]).
      - Forbidden penalty: fraction of forbidden pairs that ARE present in G_rec
        (penalises over-connected outcomes).
      - score = (required_ratio * 0.7) + ((1 - forbidden_fraction) * 0.3)

    NOTE: recovered rooms have NO semantic labels. We cannot match n_living → room[2].
    The score is purely structural (edge count + forbidden-edge absence). This is a
    documented limitation — a higher-fidelity version would require room-function
    classification (depth first, area, aspect ratio heuristics).

    Returns dict:
      score            : float ∈ [0, 1]
      required_present : int (# required edges matched in structural graph)
      required_total   : int
      forbidden_absent : int (# forbidden pairs NOT present — good)
      forbidden_total  : int
      detail           : dict with sub-scores
      limitation       : str
    """
    edges_spec         = entry.get("edges", [])
    topo_sig           = entry.get("topology_signature", {})
    forbidden_pairs    = topo_sig.get("forbidden_adjacencies", [])

    required_edges = [e for e in edges_spec if e.get("strength") == "required"]
    n_required     = len(required_edges)
    n_forbidden    = len(forbidden_pairs)

    G_rec  = _build_adjacency_graph(recovered_rooms, share_threshold_m, scale_m_per_px)
    e_rec  = G_rec.number_of_edges()
    n_rooms_rec = len(recovered_rooms)

    # ── Required edge ratio ────────────────────────────────────────────────────
    # We can't match node IDs. Proxy: compare edge count to required count.
    # (If e_rec >= n_required, proxy = 1.0; if e_rec = 0, proxy = 0.0.)
    if n_required > 0:
        required_ratio = min(1.0, e_rec / n_required)
    else:
        required_ratio = 1.0   # no required edges → trivially satisfied

    # ── Forbidden adjacency penalty ───────────────────────────────────────────
    # Max possible forbidden adjacency count in G_rec (combinatorial)
    n_nodes_spec = len(entry.get("nodes", []))
    # Forbidden fraction: we estimate how many forbidden pairs from the spec could
    # plausibly be in G_rec. Since we can't label rooms, we take a graph-density
    # heuristic: if G_rec is more connected than G_spec, penalty is higher.
    spec_edge_count = len(edges_spec)
    if spec_edge_count > 0 and n_rooms_rec > 0:
        rec_density  = e_rec / max(1, (n_rooms_rec * (n_rooms_rec - 1) / 2))
        spec_density = spec_edge_count / max(1, (n_nodes_spec * (n_nodes_spec - 1) / 2))
        # Over-connectivity factor: G_rec is proportionally denser → more likely to
        # include forbidden pairs
        over_conn     = max(0.0, rec_density - spec_density)
        # Normalise: forbidden_fraction is between 0 and 1 based on over-connectivity
        forbidden_fraction = min(1.0, over_conn * (n_forbidden / max(1, spec_edge_count)))
    else:
        forbidden_fraction = 0.0

    forbidden_absent = max(0, n_forbidden - int(round(forbidden_fraction * n_forbidden)))
    required_present = int(round(required_ratio * n_required))

    # ── Combined score ─────────────────────────────────────────────────────────
    score = (required_ratio * 0.7) + ((1.0 - forbidden_fraction) * 0.3)
    score = float(np.clip(score, 0.0, 1.0))

    return {
        "score":            score,
        "required_present": required_present,
        "required_total":   n_required,
        "forbidden_absent": forbidden_absent,
        "forbidden_total":  n_forbidden,
        "detail": {
            "rooms_recovered":      n_rooms_rec,
            "rooms_expected":       n_nodes_spec,
            "edges_recovered":      e_rec,
            "edges_required_spec":  n_required,
            "required_ratio":       round(required_ratio, 3),
            "forbidden_fraction":   round(forbidden_fraction, 3),
        },
        "limitation": (
            "Recovered rooms carry no semantic labels; faithfulness is structural only "
            "(edge-count proxy + density-based forbidden penalty). "
            "True label-to-function matching requires a downstream room classifier."
        ),
    }


# ─────────────────────────────────────────────────────────────────────────────
# 4. confidence
# ─────────────────────────────────────────────────────────────────────────────

def confidence(
    recovered_rooms: List[Polygon],
    entry: Optional[Dict[str, Any]] = None,
    *,
    walls_mask: Optional[np.ndarray] = None,
    image_shape: Optional[Tuple[int, int]] = None,
) -> Dict[str, Any]:
    """Compute a 0–1 confidence score and suggest solver fallback if low.

    Factors:
      - Room count match: how close is n_recovered to n_expected (from entry['nodes']).
      - Polygon quality: fraction of rooms that are simple (no self-intersections).
      - Wall density: fraction of image that is wall — very low → not a floor plan.

    Returns:
      score              : float ∈ [0, 1]
      fallback_suggested : bool (True when score < 0.5)
      detail             : dict
    """
    n_rec = len(recovered_rooms)

    # ── Room count factor ─────────────────────────────────────────────────────
    if entry is not None:
        n_expected = len(entry.get("nodes", []))
        if n_expected > 0:
            count_factor = 1.0 - min(1.0, abs(n_rec - n_expected) / n_expected)
        else:
            count_factor = 0.5   # no expectation — neutral
    else:
        count_factor = 0.5

    # ── Polygon quality factor ────────────────────────────────────────────────
    if n_rec > 0:
        n_simple     = sum(1 for p in recovered_rooms if p.is_simple and p.is_valid)
        quality_frac = n_simple / n_rec
    else:
        quality_frac = 0.0

    # ── Wall density factor ───────────────────────────────────────────────────
    if walls_mask is not None and image_shape is not None:
        h, w           = image_shape
        total_px       = h * w
        wall_px        = int(np.sum(walls_mask > 0))
        wall_frac      = wall_px / total_px if total_px > 0 else 0.0
        # Typical schematic: 5–30% wall pixels. Outside → likely not a floor plan.
        density_ok     = 0.02 <= wall_frac <= 0.45
        density_factor = 0.9 if density_ok else 0.2
    else:
        density_factor = 0.7   # unknown → mild penalty

    # ── Combined score ────────────────────────────────────────────────────────
    score = (count_factor * 0.5) + (quality_frac * 0.3) + (density_factor * 0.2)
    score = float(np.clip(score, 0.0, 1.0))

    return {
        "score":              score,
        "fallback_suggested": score < 0.5,
        "detail": {
            "rooms_recovered":  n_rec,
            "rooms_expected":   len(entry.get("nodes", [])) if entry else None,
            "count_factor":     round(count_factor, 3),
            "quality_fraction": round(quality_frac, 3),
            "density_factor":   round(density_factor, 3),
        },
    }
