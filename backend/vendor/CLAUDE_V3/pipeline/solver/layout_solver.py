"""Generic seed-perturbation layout solver.

Reads ANY v5 typology graph's `layout_seed` and produces a clean, non-overlapping
set of room rectangles that satisfy:
  - every `required_chain` consecutive pair shares a wall,
  - no `forbidden_adjacencies` pair shares a wall,
  - each node's area is within its `area_ratio [min,max]`.

It generalises the proven C2 sampler (`notebooks/M4_Rejection_Sampler.ipynb`,
whose hand-picked cuts xe/xk/xd/ye/yb/yp/yk are exactly this module's guide lines)
so the SAME code places `room_hub` (type L), `corridor_hub` (the C-series), and the
20-room Haussmannian.

How it works
------------
1. Read `layout_seed.rooms[]` → seed rectangles in [0,1] fractions.
2. Cluster all room edges per axis (tolerance `tol`) → shared guide lines X, Y
   (always including 0 and 1). This collapses near-duplicate edges into one cut.
3. Snap each room to a rectangular block of grid cells; resolve any overlaps by
   first-come ownership in priority order (largest seed area first).
   -> the BASE layout. For the clean EM seeds this already satisfies
   required+forbidden "by construction" (the day/night zones are separated by the
   hub band, exactly as in C2), so only the area targets remain to be met.
4. Sample the INTERIOR guide-line positions (endpoints fixed at 0/1); room blocks
   keep their cell indices, so required pairs always touch and forbidden pairs never
   do — only the room areas change. Accept the first layout with all areas in range.

`solve()` returns rectangles in BOTH footprint fractions and metres.

NOTE on Haussmannian: its authored seed is a loose intent map (overlaps + gaps), so
its base layout is approximate; the solver still returns a clean non-overlapping
tiling and flags any area/coverage shortfall in the report rather than failing hard.
"""

from __future__ import annotations

import random

from .. import standards

EPS = 1e-6
_WALL_OVERLAP_MIN = 1e-4   # min 1-D overlap to count two edges as a shared wall


# ── seed + grid ───────────────────────────────────────────────────────────────

def _seed_rects(entry: dict) -> dict[str, tuple]:
    """{id: (x0, y0, x1, y1)} in fractions, from layout_seed."""
    out = {}
    for r in entry.get("layout_seed", {}).get("rooms", []):
        out[r["id"]] = (r["x_frac"], r["y_frac"],
                        r["x_frac"] + r["w_frac"], r["y_frac"] + r["h_frac"])
    return out


def _cluster(values, tol: float) -> list[float]:
    vals = sorted(values)
    clusters, group = [], [vals[0]]
    for v in vals[1:]:
        if v - group[-1] <= tol:
            group.append(v)
        else:
            clusters.append(sum(group) / len(group))
            group = [v]
    clusters.append(sum(group) / len(group))
    return clusters


def _guide_lines(seed: dict, tol: float) -> tuple[list[float], list[float]]:
    xs_raw, ys_raw = [0.0, 1.0], [0.0, 1.0]
    for (x0, y0, x1, y1) in seed.values():
        xs_raw += [x0, x1]
        ys_raw += [y0, y1]
    xs, ys = _cluster(xs_raw, tol), _cluster(ys_raw, tol)
    xs[0], xs[-1] = 0.0, 1.0
    ys[0], ys[-1] = 0.0, 1.0
    return xs, ys


def _nearest(value: float, lines: list[float]) -> int:
    return min(range(len(lines)), key=lambda i: abs(lines[i] - value))


def _assign_indices(seed: dict, xs, ys) -> dict[str, tuple]:
    """Each room → (i0, j0, i1, j1) guide-line indices, span ≥ 1 cell."""
    out = {}
    for rid, (x0, y0, x1, y1) in seed.items():
        i0, i1 = _nearest(x0, xs), _nearest(x1, xs)
        j0, j1 = _nearest(y0, ys), _nearest(y1, ys)
        if i1 <= i0:
            i1 = min(i0 + 1, len(xs) - 1)
            i0 = max(i1 - 1, 0)
        if j1 <= j0:
            j1 = min(j0 + 1, len(ys) - 1)
            j0 = max(j1 - 1, 0)
        out[rid] = (i0, j0, i1, j1)
    return out


def _resolve_overlaps(idx: dict, seed: dict) -> dict[str, tuple]:
    """First-come cell ownership (largest seed area first); each room's final block
    is the bounding box of the cells it still owns. Clean seeds: identity."""
    def area(rid):
        x0, y0, x1, y1 = seed[rid]
        return (x1 - x0) * (y1 - y0)
    priority = sorted(idx, key=area, reverse=True)

    owner: dict[tuple, str] = {}
    for rid in priority:
        i0, j0, i1, j1 = idx[rid]
        for ci in range(i0, i1):
            for cj in range(j0, j1):
                owner.setdefault((ci, cj), rid)

    final = {}
    for rid in idx:
        cells = [c for c, o in owner.items() if o == rid]
        if cells:
            i0 = min(c[0] for c in cells); i1 = max(c[0] for c in cells) + 1
            j0 = min(c[1] for c in cells); j1 = max(c[1] for c in cells) + 1
            final[rid] = (i0, j0, i1, j1)
        else:
            final[rid] = idx[rid]   # kept its snapped block (lost all cells → rare)
    return final


def _rects(idx: dict, xs, ys) -> dict[str, tuple]:
    return {rid: (xs[i0], ys[j0], xs[i1], ys[j1]) for rid, (i0, j0, i1, j1) in idx.items()}


# ── adjacency + constraints ───────────────────────────────────────────────────

def _share_wall(a: tuple, b: tuple) -> bool:
    ax0, ay0, ax1, ay1 = a
    bx0, by0, bx1, by1 = b
    if abs(ax1 - bx0) < EPS or abs(bx1 - ax0) < EPS:        # vertical shared edge
        if min(ay1, by1) - max(ay0, by0) > _WALL_OVERLAP_MIN:
            return True
    if abs(ay1 - by0) < EPS or abs(by1 - ay0) < EPS:        # horizontal shared edge
        if min(ax1, bx1) - max(ax0, bx0) > _WALL_OVERLAP_MIN:
            return True
    return False


def rect_adjacency(rects: dict[str, tuple]) -> dict[str, set]:
    adj = {rid: set() for rid in rects}
    ids = list(rects)
    for a in range(len(ids)):
        for b in range(a + 1, len(ids)):
            if _share_wall(rects[ids[a]], rects[ids[b]]):
                adj[ids[a]].add(ids[b])
                adj[ids[b]].add(ids[a])
    return adj


def shared_wall_m(a: tuple, b: tuple, w_m: float, d_m: float) -> float:
    """Length (metres) of the shared wall between two fraction-rects (0 if none).
    Used to test whether a required adjacency can host an actual door."""
    ax0, ay0, ax1, ay1 = a
    bx0, by0, bx1, by1 = b
    if abs(ax1 - bx0) < EPS or abs(bx1 - ax0) < EPS:        # vertical shared edge
        oy = min(ay1, by1) - max(ay0, by0)
        if oy > _WALL_OVERLAP_MIN:
            return oy * d_m
    if abs(ay1 - by0) < EPS or abs(by1 - ay0) < EPS:        # horizontal shared edge
        ox = min(ax1, bx1) - max(ax0, bx0)
        if ox > _WALL_OVERLAP_MIN:
            return ox * w_m
    return 0.0


def _area_targets(entry: dict) -> dict[str, tuple]:
    out = {}
    for n in entry.get("nodes", []):
        ar = n.get("area_ratio")
        if ar and "min" in ar and "max" in ar:
            out[n["id"]] = (ar["min"], ar["max"])
    return out


def _required_pairs(entry: dict) -> list[tuple]:
    pairs = []
    for ch in entry.get("topology_signature", {}).get("required_chains", []):
        for a, b in zip(ch, ch[1:]):
            pairs.append((a, b))
    return pairs


def _forbidden_pairs(entry: dict) -> list[tuple]:
    return [tuple(p) for p in entry.get("topology_signature", {}).get("forbidden_adjacencies", [])]


def _node_index(entry: dict) -> dict[str, dict]:
    return {n["id"]: n for n in entry.get("nodes", [])}


def validate_layout(rects: dict[str, tuple], entry: dict, footprint_m: tuple | None = None) -> dict:
    """Validate a layout against the graph + universal habitability standards.

    HARD constraints (define `struct_ok`):
      * required_chains realised (shared wall), forbidden_adjacencies absent;
      * every room's shorter side >= standards.MIN_WIDTH_M[function_category]
        (needs `footprint_m=(W,D)` to measure in metres) — kills unusable thin rooms;
      * every is_entry node touches the footprint perimeter (the front door reaches
        the outside).
    SOFT constraint (`area_ok`): each area_ratio within [min,max]. Area uses the
    dwelling INTERIOR as denominator (rooms without an area_ratio — outdoor loggia,
    shared gallery — are excluded), so e.g. type L is measured against enclosed area.
    """
    adj = rect_adjacency(rects)
    nidx = _node_index(entry)
    # a required adjacency must share a wall wide enough for a real door (>= MIN_DOOR_M),
    # not merely touch — this is the "WC reachable from the corridor" guarantee. Without
    # a footprint we fall back to the binary touch test.
    if footprint_m is not None:
        W, D = footprint_m
        missing = [(a, b) for a, b in _required_pairs(entry)
                   if a in rects and b in rects
                   and shared_wall_m(rects[a], rects[b], W, D) < standards.MIN_DOOR_M - 1e-6]
    else:
        missing = [(a, b) for a, b in _required_pairs(entry)
                   if a in adj and b in adj and b not in adj[a]]
    violated = [(a, b) for a, b in _forbidden_pairs(entry)
                if a in adj and b in adj and b in adj[a]]

    # area (soft), interior-denominator
    targets = _area_targets(entry)
    non_counted = sum((x1 - x0) * (y1 - y0) for rid, (x0, y0, x1, y1) in rects.items()
                      if rid not in targets)
    denom = max(1e-6, 1.0 - non_counted)
    area_bad = []
    for rid, (lo, hi) in targets.items():
        if rid in rects:
            x0, y0, x1, y1 = rects[rid]
            frac = (x1 - x0) * (y1 - y0) / denom
            if not (lo - 1e-3 <= frac <= hi + 1e-3):
                area_bad.append((rid, round(frac, 4), lo, hi))

    # minimum usable width (hard) — measured in metres
    thin = []
    if footprint_m is not None:
        W, D = footprint_m
        for rid, (x0, y0, x1, y1) in rects.items():
            wmin = standards.min_width_for(nidx.get(rid, {}).get("function_category", ""))
            short = min((x1 - x0) * W, (y1 - y0) * D)
            if short < wmin - 1e-6:
                thin.append((rid, round(short, 2), wmin))

    # entry on the footprint perimeter (hard)
    entry_off = []
    for rid, n in nidx.items():
        if n.get("is_entry") and rid in rects:
            x0, y0, x1, y1 = rects[rid]
            on_perim = x0 <= EPS or y0 <= EPS or x1 >= 1 - EPS or y1 >= 1 - EPS
            if not on_perim:
                entry_off.append(rid)

    coverage = sum((x1 - x0) * (y1 - y0) for (x0, y0, x1, y1) in rects.values())
    struct_ok = not (missing or violated or thin or entry_off)
    area_ok = not area_bad
    return {"ok": struct_ok and area_ok, "struct_ok": struct_ok, "area_ok": area_ok,
            "missing_required": missing, "forbidden_violations": violated,
            "min_dim_violations": thin, "entry_off_perimeter": entry_off,
            "area_violations": area_bad, "coverage": round(coverage, 4)}


# ── guide-line sampling ───────────────────────────────────────────────────────

def _interval_minima(idx: dict, nidx: dict, w_m: float, d_m: float,
                     n_x: int, n_y: int, floor_gap: float) -> tuple[list, list]:
    """Per guide-line-interval minimum gap (in fractions) so every room keeps its
    habitable min width. A room's min_width is distributed across the intervals it
    spans: a single-cell room forces its one interval to >= min_width; a multi-cell
    room (split by another column's cut) forces each of its k intervals to >=
    min_width/k, so the SUM (its true width) is still >= min_width. Raising a minimum
    is always safe for OTHER rooms (a wider gap never violates a min-width); the only
    failure mode is the minima summing past 1.0 -> the footprint genuinely cannot hold
    this program at habitable widths (a real over-constraint, reported as 'thin')."""
    xmin = [floor_gap] * max(n_x - 1, 0)
    ymin = [floor_gap] * max(n_y - 1, 0)
    for rid, (i0, j0, i1, j1) in idx.items():
        mw = standards.min_width_for(nidx.get(rid, {}).get("function_category", ""))
        nx, ny = max(i1 - i0, 1), max(j1 - j0, 1)
        for k in range(i0, i1):
            if 0 <= k < len(xmin):
                xmin[k] = max(xmin[k], (mw / w_m) / nx)
        for k in range(j0, j1):
            if 0 <= k < len(ymin):
                ymin[k] = max(ymin[k], (mw / d_m) / ny)
    return xmin, ymin


def _sample_lines(base: list[float], rng: random.Random, jitter: float, minima: list[float]) -> list[float]:
    """Jitter interior lines around their base positions; keep order, endpoints, and
    the per-interval minimum gaps (so rooms cannot collapse below their min width)."""
    n = len(base)
    if n <= 2:
        return list(base)
    interior = sorted(min(max(base[i] + rng.uniform(-jitter, jitter), 1e-3), 1 - 1e-3)
                      for i in range(1, n - 1))
    lines = [0.0] + interior + [1.0]
    for i in range(1, n):                       # forward pass: enforce minimum gaps
        if lines[i] - lines[i - 1] < minima[i - 1]:
            lines[i] = lines[i - 1] + minima[i - 1]
    if lines[-1] > 1.0:                          # overran: squeeze interior back under 1.0
        span = lines[-2] - lines[0]
        if span > 0:
            scale = max(0.0, (1.0 - minima[-1] - lines[0])) / span
            for i in range(1, n - 1):
                lines[i] = lines[0] + (lines[i] - lines[0]) * scale
        lines[-1] = 1.0
    return lines


# ── public API ────────────────────────────────────────────────────────────────

def _footprint_dims(entry: dict, footprint) -> tuple[float, float]:
    if footprint is not None:
        if isinstance(footprint, (tuple, list)) and len(footprint) == 2:
            return float(footprint[0]), float(footprint[1])
        # a Shapely polygon → use its bounding box
        minx, miny, maxx, maxy = footprint.bounds
        return maxx - minx, maxy - miny
    dims = (entry.get("topology_signature", {})
            .get("reference_plan", {}).get("estimated_dimensions_m", {}))
    return float(dims.get("width_ew_m", 8.0)), float(dims.get("depth_ns_m", 8.0))


def _to_metres(rects: dict[str, tuple], w_m: float, d_m: float) -> dict[str, tuple]:
    """fraction rects → {id: (x0_m, y0_m, w_m, l_m)} for Cell.Prism lowerleft."""
    return {rid: (x0 * w_m, y0 * d_m, (x1 - x0) * w_m, (y1 - y0) * d_m)
            for rid, (x0, y0, x1, y1) in rects.items()}


def _score(report: dict) -> int:
    """Hard violations (topology + habitability) dominate; area breaks ties."""
    hard = (len(report["forbidden_violations"]) + len(report["missing_required"])
            + len(report["min_dim_violations"]) + len(report["entry_off_perimeter"]))
    return hard * 1000 + len(report["area_violations"])


def solve(entry: dict, footprint=None, n_max: int = 20000, seed: int = 42,
          tol: float = 0.03, jitter: float = 0.08, min_gap: float = 0.02) -> dict:
    """Solve a typology graph into room rectangles fitted to a footprint.

    Parameters
    ----------
    entry      : a v5 typology graph dict (must have `layout_seed`).
    footprint  : None (use the entry's reference_plan dims), a (width_m, depth_m)
                 tuple, or a Shapely polygon (its bbox is used).
    n_max      : max sampling iterations.

    Returns dict: rooms_frac, rooms_m, footprint_m, iterations, report, ok, mode.
    """
    rng = random.Random(seed)
    seed_rects = _seed_rects(entry)
    if not seed_rects:
        raise ValueError(f"{entry.get('graph_id')}: no layout_seed to solve from")

    xs0, ys0 = _guide_lines(seed_rects, tol)
    idx = _resolve_overlaps(_assign_indices(seed_rects, xs0, ys0), seed_rects)

    w_m, d_m = _footprint_dims(entry, footprint)
    # per-interval minimum gaps so the sampler can't collapse a room below its min width
    nidx = _node_index(entry)
    xmin, ymin = _interval_minima(idx, nidx, w_m, d_m, len(xs0), len(ys0), min_gap)
    # provable over-constraint: if the required minimum widths must sum past the
    # footprint on an axis, NO layout can be habitable here (the thesis finding made
    # rigorous — too many minimum-width rooms for the floor).
    min_infeasible = ([f"x:{sum(xmin):.2f}>1"] if sum(xmin) > 1 + 1e-6 else []) \
        + ([f"y:{sum(ymin):.2f}>1"] if sum(ymin) > 1 + 1e-6 else [])

    def result(rects, report, iters, mode):
        return {"rooms_frac": rects, "rooms_m": _to_metres(rects, w_m, d_m),
                "footprint_m": (w_m, d_m), "iterations": iters, "report": report,
                "ok": report["struct_ok"], "area_ok": report["area_ok"],
                "min_infeasible": min_infeasible, "mode": mode}

    best = best_score = None                 # overall best by score (fallback)
    best_struct = best_struct_area = None    # best structurally-clean by #area violations
    for it in range(max(1, n_max)):
        xs = _sample_lines(xs0, rng, 0.0 if it == 0 else jitter, xmin)
        ys = _sample_lines(ys0, rng, 0.0 if it == 0 else jitter, ymin)
        rects = _rects(idx, xs, ys)
        report = validate_layout(rects, entry, footprint_m=(w_m, d_m))
        if report["ok"]:                     # fully clean: structure + areas
            return result(rects, report, it + 1, "exact")
        sc = _score(report)
        if best_score is None or sc < best_score:
            best_score, best = sc, (rects, report)
        if report["struct_ok"]:
            n_area = len(report["area_violations"])
            if best_struct_area is None or n_area < best_struct_area:
                best_struct_area, best_struct = n_area, (rects, report)

    if best_struct is not None:              # topology faithful, areas best-effort
        return result(*best_struct, n_max, "structure_ok")
    # provably over-constrained at habitable widths vs merely unlucky sampling
    mode = "infeasible_min_width" if min_infeasible else "best_effort"
    return result(*best, n_max, mode)
