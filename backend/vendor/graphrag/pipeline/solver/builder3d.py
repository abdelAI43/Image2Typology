"""rooms -> TopologicPy 3D geometry + adjacency graph, for in-notebook 3D.

Lifted from `notebooks/C2_3D_Spatial_Representation.ipynb` and generalised to read
any v5 entry. Consumes the metres-rectangles from `layout_solver.solve()`
(`result["rooms_m"]`).

Two robustness choices vs the original notebook:
  * `build_geometry` returns a CellComplex when `CellComplex.ByCells` cleanly merges
    every room (the clean EM grids), else falls back to a Cluster of prisms so NO
    room is ever dropped (CellComplex.ByCells silently merges some T-junction cells,
    e.g. Haussmannian's salle-à-manger / couloir).
  * `adjacency_graph` is built from the solver's room rectangles (`rect_adjacency`)
    via `Graph.ByVerticesEdges`, not `Graph.ByTopology`. This is both more robust
    (graph vertices reliably carry metadata) and exactly the geometric adjacency the
    faithfulness check compares against the JSON edges.

Doors (the S02-05 model): a required/preferred adjacency becomes a >= MIN_DOOR_M door
on the rooms' shared wall, plus a front door on the entry node's perimeter wall. The
ACCESS graph (rooms + door nodes) is the door-aware counterpart of the adjacency
graph — Jabi's `Graph.ByTopology(viaSharedApertures=True)`, built robustly here so it
also works for the Cluster-fallback geometries.

Public API
----------
node_meta_from_entry(entry)             -> {id: {...display fields...}}
build_geometry(rooms_m, meta, h)        -> (topology, kind)   kind in {"cellcomplex","cluster"}
adjacency_graph(rooms_m, meta)          -> (graph, adjacency_dict)
door_segments(rooms_m, entry, fp_m)     -> [door dicts] (interior doors + the front door)
door_geometry(doors, h)                 -> Cluster of door-leaf boxes (for the 3D view)
access_graph(rooms_m, entry, meta, fp_m)-> (graph, doors)   rooms + door nodes
show(geometry, graph=None, **kw)        -> Topology.Show wrapper (renderer="vscode")
"""

from __future__ import annotations

from topologicpy.Vertex import Vertex
from topologicpy.Edge import Edge
from topologicpy.Cell import Cell
from topologicpy.CellComplex import CellComplex
from topologicpy.Cluster import Cluster
from topologicpy.Topology import Topology
from topologicpy.Dictionary import Dictionary
from topologicpy.Graph import Graph

from .layout_solver import rect_adjacency
from .. import standards

# function_category -> fill colour (architect-legible palette, matches plot_graph.py)
FUNCTION_COLORS = {
    "social":      "#E8D4B8",   # warm beige  — salons, living
    "service":     "#C8E0B8",   # light green — kitchen, office
    "private":     "#B8CCE0",   # soft blue   — bedrooms
    "circulation": "#F0E8D8",   # pale tan    — corridor, stairs
    "transition":  "#E0D0C0",   # muted tan   — hall, vestibule
    "wellness":    "#D0E8E8",   # pale cyan   — bath, wc
    "outdoor":     "#D8E8C0",   # light olive — loggia, balcony
}
FLOOR_HEIGHT = 2.7   # m — Klein's minimum habitable storey height


def node_meta_from_entry(entry: dict) -> dict[str, dict]:
    """{id: {label, display_label, function, color, is_hub, sun_orientation}}."""
    meta = {}
    for n in entry.get("nodes", []):
        fc = n.get("function_category", "")
        meta[n["id"]] = {
            "label":           n.get("label", n["id"]),
            "display_label":   n.get("display_label", n.get("label", n["id"])),
            "function":        fc,
            "color":           n.get("color_hint") or FUNCTION_COLORS.get(fc, "#CCCCCC"),
            "is_hub":          bool(n.get("is_hub", False)),
            "sun_orientation": n.get("sun_orientation", "any"),
        }
    return meta


def _rooms_to_rects(rooms_m: dict[str, tuple]) -> dict[str, tuple]:
    """(x0,y0,w,l) -> (x0,y0,x1,y1)."""
    return {rid: (x0, y0, x0 + w, y0 + l) for rid, (x0, y0, w, l) in rooms_m.items()}


def _build_cells(rooms_m: dict[str, tuple], meta: dict[str, dict], h: float) -> list:
    cells = []
    for rid, (x0, y0, w, l) in rooms_m.items():
        if w <= 1e-6 or l <= 1e-6:
            continue
        cell = Cell.Prism(origin=Vertex.ByCoordinates(x0, y0, 0.0),
                          width=w, length=l, height=h, placement="lowerleft")
        m = meta.get(rid, {})
        d = Dictionary.ByKeysValues(
            ["id", "label", "display_label", "function", "color", "is_hub",
             "sun_orientation", "area_m2"],
            [rid, m.get("label", rid), m.get("display_label", rid), m.get("function", ""),
             m.get("color", "#CCCCCC"), m.get("is_hub", False),
             m.get("sun_orientation", "any"), round(w * l, 2)])
        cell = Topology.SetDictionary(cell, d)   # must reassign
        cells.append(cell)
    return cells


def build_geometry(rooms_m: dict[str, tuple], meta: dict[str, dict],
                   floor_height: float = FLOOR_HEIGHT):
    """Build 3D geometry that preserves EVERY room. Returns (topology, kind).

    Prefers a true non-manifold CellComplex; falls back to a Cluster of prisms if
    ByCells would drop/merge any room (so the figure always shows all rooms)."""
    cells = _build_cells(rooms_m, meta, floor_height)
    complex_ = CellComplex.ByCells(cells, transferDictionaries=True, silent=True)
    n_kept = len(Topology.Cells(complex_)) if complex_ is not None else 0
    if complex_ is not None and n_kept >= len(cells):
        return complex_, "cellcomplex"
    return Cluster.ByTopologies(cells), "cluster"


def adjacency_graph(rooms_m: dict[str, tuple], meta: dict[str, dict],
                    floor_height: float = FLOOR_HEIGHT):
    """Geometric adjacency graph from the solver's rectangles (shared walls), placed
    at room centroids so it sits inside the 3D model. Returns (graph, adjacency_dict).
    Vertices styled by function colour + degree (hub larger)."""
    rects = _rooms_to_rects(rooms_m)
    adj = rect_adjacency(rects)
    z = floor_height / 2
    vmap = {}
    for rid, (x0, y0, w, l) in rooms_m.items():
        m = meta.get(rid, {})
        deg = len(adj.get(rid, ()))
        size = int((26 + 7 * deg) * (1.5 if m.get("is_hub") else 1.0))
        v = Vertex.ByCoordinates(x0 + w / 2, y0 + l / 2, z)
        d = Dictionary.ByKeysValues(
            ["id", "vertex_label", "vertex_color", "vertex_size", "is_hub"],
            [rid, m.get("display_label", rid), m.get("color", "#AAAAAA"), size,
             bool(m.get("is_hub", False))])
        v = Topology.SetDictionary(v, d)   # must reassign
        vmap[rid] = v

    seen, edges = set(), []
    for a, nbrs in adj.items():
        for b in nbrs:
            key = tuple(sorted((a, b)))
            if key in seen or a not in vmap or b not in vmap:
                continue
            seen.add(key)
            edges.append(Edge.ByStartVertexEndVertex(vmap[a], vmap[b]))
    graph = Graph.ByVerticesEdges(list(vmap.values()), edges)
    return graph, adj


# ── doors + access graph (Jabi S02-05 model) ──────────────────────────────────

def _rect_m(rooms_m, rid):
    x0, y0, w, l = rooms_m[rid]
    return (x0, y0, x0 + w, y0 + l)


def _shared_wall_seg_m(a, b, eps=1e-3):
    """Shared-wall segment between two metre-rects: ('v'|'h', x, y, length) or None.
    'v' = vertical wall at constant x (door opening spans y); 'h' = horizontal."""
    ax0, ay0, ax1, ay1 = a
    bx0, by0, bx1, by1 = b
    if abs(ax1 - bx0) < eps or abs(bx1 - ax0) < eps:
        x = ax1 if abs(ax1 - bx0) < eps else ax0
        lo, hi = max(ay0, by0), min(ay1, by1)
        if hi - lo > eps:
            return ("v", x, (lo + hi) / 2, hi - lo)
    if abs(ay1 - by0) < eps or abs(by1 - ay0) < eps:
        y = ay1 if abs(ay1 - by0) < eps else ay0
        lo, hi = max(ax0, bx0), min(ax1, bx1)
        if hi - lo > eps:
            return ("h", (lo + hi) / 2, y, hi - lo)
    return None


def door_segments(rooms_m: dict[str, tuple], entry: dict, footprint_m: tuple | None = None) -> list[dict]:
    """One door per required/preferred adjacency (on the shared wall) + a front door on
    the is_entry node's perimeter wall. `fits` = the shared wall is >= MIN_DOOR_M."""
    nidx = {n["id"]: n for n in entry.get("nodes", [])}
    doors = []
    for e in entry.get("edges", []):
        if e.get("strength") not in ("required", "preferred"):
            continue
        a, b = e["source"], e["target"]
        if a not in rooms_m or b not in rooms_m:
            continue
        seg = _shared_wall_seg_m(_rect_m(rooms_m, a), _rect_m(rooms_m, b))
        if seg is None:
            doors.append({"a": a, "b": b, "kind": "interior", "strength": e["strength"], "fits": False})
        else:
            axis, x, y, length = seg
            doors.append({"a": a, "b": b, "kind": "interior", "strength": e["strength"],
                          "axis": axis, "x": x, "y": y, "length": round(length, 2),
                          "fits": length >= standards.MIN_DOOR_M - 1e-6})
    if footprint_m is not None:
        W, D = footprint_m
        for rid, n in nidx.items():
            if not (n.get("is_entry") and rid in rooms_m):
                continue
            x0, y0, x1, y1 = _rect_m(rooms_m, rid)
            if x0 <= 1e-3:
                axis, x, y, length = "v", x0, (y0 + y1) / 2, y1 - y0
            elif x1 >= W - 1e-3:
                axis, x, y, length = "v", x1, (y0 + y1) / 2, y1 - y0
            elif y0 <= 1e-3:
                axis, x, y, length = "h", (x0 + x1) / 2, y0, x1 - x0
            elif y1 >= D - 1e-3:
                axis, x, y, length = "h", (x0 + x1) / 2, y1, x1 - x0
            else:
                continue   # entry not on perimeter (solver should prevent this)
            doors.append({"a": "OUTSIDE", "b": rid, "kind": "entry", "strength": "required",
                          "axis": axis, "x": x, "y": y, "length": round(length, 2),
                          "fits": length >= standards.MIN_DOOR_M - 1e-6})
    return doors


def door_geometry(doors: list[dict], floor_height: float = FLOOR_HEIGHT, leaf: float = 0.12):
    """A thin door-leaf box per fitting door, for the 3D view. Returns a Cluster or None."""
    dw = standards.MIN_DOOR_M
    boxes = []
    for d in doors:
        if not d.get("fits") or "axis" not in d:
            continue
        if d["axis"] == "v":
            o = Vertex.ByCoordinates(d["x"] - leaf / 2, d["y"] - dw / 2, 0.0)
            boxes.append(Cell.Prism(origin=o, width=leaf, length=dw, height=floor_height, placement="lowerleft"))
        else:
            o = Vertex.ByCoordinates(d["x"] - dw / 2, d["y"] - leaf / 2, 0.0)
            boxes.append(Cell.Prism(origin=o, width=dw, length=leaf, height=floor_height, placement="lowerleft"))
    return Cluster.ByTopologies(boxes) if boxes else None


def access_graph(rooms_m: dict[str, tuple], entry: dict, meta: dict[str, dict],
                 footprint_m: tuple | None = None, floor_height: float = FLOOR_HEIGHT):
    """Access graph (rooms + door nodes) — the door-aware counterpart of the adjacency
    graph (Jabi's viaSharedApertures). Returns (graph, doors). Door nodes are small dark
    vertices sitting on the shared walls; the front-door node sits on the perimeter."""
    z = floor_height / 2
    doors = door_segments(rooms_m, entry, footprint_m)
    vmap = {}
    for rid, (x0, y0, w, l) in rooms_m.items():
        m = meta.get(rid, {})
        v = Vertex.ByCoordinates(x0 + w / 2, y0 + l / 2, z)
        d = Dictionary.ByKeysValues(
            ["id", "vertex_label", "vertex_color", "vertex_size", "node_kind"],
            [rid, m.get("display_label", rid), m.get("color", "#AAAAAA"),
             int(34 if m.get("is_hub") else 24), "room"])
        v = Topology.SetDictionary(v, d)
        vmap[rid] = v
    verts, edges = list(vmap.values()), []
    for i, dr in enumerate(doors):
        if not dr.get("fits"):
            continue
        dv = Vertex.ByCoordinates(dr["x"], dr["y"], z)
        is_entry = dr["kind"] == "entry"
        dd = Dictionary.ByKeysValues(
            ["id", "vertex_label", "vertex_color", "vertex_size", "node_kind"],
            [f"door_{i}", "front door" if is_entry else "door",
             "#B22222" if is_entry else "#333333", 14 if is_entry else 9, "door"])
        dv = Topology.SetDictionary(dv, dd)
        verts.append(dv)
        if is_entry:
            edges.append(Edge.ByStartVertexEndVertex(dv, vmap[dr["b"]]))
        elif dr["a"] in vmap and dr["b"] in vmap:
            edges.append(Edge.ByStartVertexEndVertex(vmap[dr["a"]], dv))
            edges.append(Edge.ByStartVertexEndVertex(dv, vmap[dr["b"]]))
    return Graph.ByVerticesEdges(verts, edges), doors


def show(geometry, graph=None, *, renderer: str = "vscode", camera=None,
         width: int = 720, height: int = 560, **kw):
    """Topology.Show wrapper with sensible defaults for the notebooks."""
    args = dict(faceOpacity=0.18, edgeColor="#AAAAAA", edgeWidth=1,
                backgroundColor="white", width=width, height=height, renderer=renderer)
    if graph is not None:
        args.update(showVertexLabel=True, vertexLabelKey="vertex_label",
                    vertexSizeKey="vertex_size", vertexColorKey="vertex_color")
    if camera is not None:
        args["camera"] = camera
    args.update(kw)
    parts = [geometry] + ([graph] if graph is not None else [])
    return Topology.Show(*parts, **args)
