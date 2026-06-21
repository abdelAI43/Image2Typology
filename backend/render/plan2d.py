"""2D floor plan renderer.

Given solver room rectangles + the typology graph entry (for labels/colors) + door
segments, draws a clean schematic labeled floor plan as a PNG suitable for passing
back to an image model.

Public API
----------
render_plan(rooms_m, entry, footprint_m, dpi=160) -> bytes (PNG)
"""

from __future__ import annotations

import io
import math
from typing import Optional

import matplotlib
matplotlib.use("Agg")   # headless — no display required
import matplotlib.pyplot as plt
import matplotlib.patches as mpatches
from matplotlib.patches import FancyArrowPatch

# function_category → fill colour (matches builder3d.py palette)
_FUNCTION_COLORS = {
    "social":      "#E8D4B8",
    "service":     "#C8E0B8",
    "private":     "#B8CCE0",
    "circulation": "#F0E8D8",
    "transition":  "#E0D0C0",
    "wellness":    "#D0E8E8",
    "outdoor":     "#D8E8C0",
}
_FALLBACK_COLOR = "#DDDDDD"
_WALL_COLOR     = "#333333"
_DOOR_COLOR     = "#CC3333"
_ENTRY_COLOR    = "#AA0000"
_LABEL_COLOR    = "#222222"
_HUB_HATCH      = "/"


def _hex_to_mpl(hex_str: str) -> tuple:
    """#RRGGBB → (r, g, b) floats 0-1."""
    h = hex_str.lstrip("#")
    try:
        return tuple(int(h[i:i+2], 16) / 255 for i in (0, 2, 4))
    except (ValueError, IndexError):
        return (0.85, 0.85, 0.85)


def _node_meta(entry: dict) -> dict[str, dict]:
    """{id: {label, color, is_hub, function}}."""
    meta = {}
    for n in entry.get("nodes", []):
        fc = n.get("function_category", "")
        meta[n["id"]] = {
            "label":     n.get("display_label") or n.get("label") or n["id"],
            "color":     n.get("color_hint") or _FUNCTION_COLORS.get(fc, _FALLBACK_COLOR),
            "is_hub":    bool(n.get("is_hub", False)),
            "function":  fc,
            "is_entry":  bool(n.get("is_entry", False)),
        }
    return meta


def _door_segs(rooms_m: dict[str, tuple], entry: dict,
               footprint_m: Optional[tuple]) -> list[dict]:
    """Thin wrapper that calls pipeline_bridge.door_segments safely."""
    try:
        from pipeline_bridge import door_segments
        return door_segments(rooms_m, entry, footprint_m=footprint_m)
    except Exception:
        return []


def _wrap_label(text: str, max_chars: int = 12) -> str:
    """Break long labels into two lines at the last space before max_chars."""
    if len(text) <= max_chars:
        return text
    # try to split at a space or underscore
    best = -1
    for i, ch in enumerate(text[:max_chars]):
        if ch in (" ", "_", "-"):
            best = i
    if best > 0:
        return text[:best].replace("_", " ") + "\n" + text[best+1:].replace("_", " ")
    return text[:max_chars].replace("_", " ") + "\n" + text[max_chars:].replace("_", " ")


def render_outline(
    footprint_m: Optional[tuple] = None,
    polygon_wkt: Optional[str] = None,
    dpi: int = 160,
) -> bytes:
    """Draw ONLY the footprint boundary (clean, on white) — the blank canvas an
    image model is asked to fill with an architecturally-resolved plan.

    Prefers the real polygon (polygon_wkt) so non-rectangular footprints are honoured;
    falls back to a (W, D) rectangle.
    """
    coords = None
    if polygon_wkt:
        try:
            from shapely import wkt as _wkt
            poly = _wkt.loads(polygon_wkt)
            if hasattr(poly, "geoms"):
                poly = max(poly.geoms, key=lambda g: g.area)
            coords = list(poly.exterior.coords)
        except Exception:
            coords = None
    if not coords:
        W, D = (float(footprint_m[0]), float(footprint_m[1])) if footprint_m else (10.0, 10.0)
        coords = [(0, 0), (W, 0), (W, D), (0, D), (0, 0)]

    xs = [c[0] for c in coords]
    ys = [c[1] for c in coords]
    W = max(xs) - min(xs)
    D = max(ys) - min(ys)
    scale = min(10.0 / max(W, D, 1e-6), 1.2)
    fig, ax = plt.subplots(figsize=(max(4.0, min(W * scale, 12.0)),
                                    max(3.5, min(D * scale, 12.0))), dpi=dpi)
    fig.patch.set_facecolor("white")
    ax.set_facecolor("white")

    ring = coords[:-1] if (len(coords) > 1 and coords[0] == coords[-1]) else coords
    ax.add_patch(mpatches.Polygon(
        ring, closed=True, facecolor="#FAFAF7", edgecolor="#111111", linewidth=3.0, zorder=2))

    pad = max(W, D) * 0.06
    ax.set_xlim(min(xs) - pad, max(xs) + pad)
    ax.set_ylim(min(ys) - pad, max(ys) + pad)
    ax.set_aspect("equal")
    ax.axis("off")

    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=dpi, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    buf.seek(0)
    return buf.read()


def render_plan(
    rooms_m: dict[str, tuple],
    entry: dict,
    footprint_m: Optional[tuple] = None,
    dpi: int = 160,
) -> bytes:
    """Render a schematic 2D floor plan and return PNG bytes.

    Parameters
    ----------
    rooms_m      : {room_id: (x0, y0, w, l)} in metres — solver output
    entry        : typology graph dict (for labels / colors / door logic)
    footprint_m  : (W, D) metres; if None inferred from room bboxes
    dpi          : output PNG resolution
    """
    if not rooms_m:
        raise ValueError("rooms_m is empty — nothing to render")

    meta = _node_meta(entry)
    doors = _door_segs(rooms_m, entry, footprint_m)

    # Determine figure extents
    if footprint_m is not None:
        W, D = float(footprint_m[0]), float(footprint_m[1])
    else:
        all_x = [x0 + w for _, (x0, _, w, _) in rooms_m.items()] + [x0 for _, (x0, _, _, _) in rooms_m.items()]
        all_y = [y0 + l for _, (_, y0, _, l) in rooms_m.items()] + [y0 for _, (_, y0, _, _) in rooms_m.items()]
        W = max(all_x) if all_x else 10.0
        D = max(all_y) if all_y else 10.0

    # Figure size: keep ~1 m ≈ 1 inch at 80 dpi, cap to 12×12 in
    scale = min(10.0 / max(W, D), 1.2)
    fig_w = max(4.0, min(W * scale, 12.0))
    fig_h = max(3.5, min(D * scale, 12.0))
    fig, ax = plt.subplots(figsize=(fig_w, fig_h), dpi=dpi)
    ax.set_facecolor("#F5F5F0")
    fig.patch.set_facecolor("white")

    # ── Draw rooms ────────────────────────────────────────────────────────────
    for rid, (x0, y0, w, l) in rooms_m.items():
        if w <= 1e-6 or l <= 1e-6:
            continue
        m    = meta.get(rid, {})
        fc   = _hex_to_mpl(m.get("color", _FALLBACK_COLOR))
        rect = mpatches.FancyBboxPatch(
            (x0, y0), w, l,
            boxstyle="square,pad=0",
            facecolor=fc,
            edgecolor=_WALL_COLOR,
            linewidth=1.4,
            zorder=2,
        )
        ax.add_patch(rect)

        # Hub hatching
        if m.get("is_hub"):
            hatch = mpatches.FancyBboxPatch(
                (x0, y0), w, l,
                boxstyle="square,pad=0",
                facecolor="none",
                edgecolor=_WALL_COLOR,
                linewidth=0,
                hatch=_HUB_HATCH,
                alpha=0.18,
                zorder=3,
            )
            ax.add_patch(hatch)

        # Room label — font size proportional to room size
        cx, cy = x0 + w / 2, y0 + l / 2
        area_m2 = w * l
        fs = max(5.0, min(7.5, 6.0 * math.sqrt(area_m2 / max(W * D, 1e-6)) * 3))
        label = _wrap_label(m.get("label", rid))
        ax.text(
            cx, cy, label,
            ha="center", va="center",
            fontsize=fs,
            color=_LABEL_COLOR,
            fontweight="semibold",
            zorder=5,
            wrap=False,
            multialignment="center",
        )

        # Entry marker (small triangle on the perimeter face)
        if m.get("is_entry"):
            ax.text(cx, y0 + 0.10, "▼", ha="center", va="bottom",
                    fontsize=fs * 1.1, color=_ENTRY_COLOR, zorder=6)

    # ── Draw doors ────────────────────────────────────────────────────────────
    for dr in doors:
        if not dr.get("fits"):
            continue
        axis = dr.get("axis")
        x, y = dr.get("x", 0), dr.get("y", 0)
        length = dr.get("length", 0.9)
        color  = _ENTRY_COLOR if dr.get("kind") == "entry" else _DOOR_COLOR
        lw     = 2.0 if dr.get("kind") == "entry" else 1.6

        if axis == "v":
            half = length / 2
            ax.plot([x, x], [y - half, y + half], color=color, lw=lw,
                    solid_capstyle="round", zorder=7)
            ax.plot([x], [y], marker="D", markersize=3, color=color, zorder=8)
        elif axis == "h":
            half = length / 2
            ax.plot([x - half, x + half], [y, y], color=color, lw=lw,
                    solid_capstyle="round", zorder=7)
            ax.plot([x], [y], marker="D", markersize=3, color=color, zorder=8)

    # ── Footprint outline ─────────────────────────────────────────────────────
    outline = mpatches.Rectangle(
        (0, 0), W, D,
        linewidth=2.2,
        edgecolor="#111111",
        facecolor="none",
        zorder=9,
    )
    ax.add_patch(outline)

    # ── Axis cosmetics ────────────────────────────────────────────────────────
    pad = max(W, D) * 0.04
    ax.set_xlim(-pad, W + pad)
    ax.set_ylim(-pad, D + pad)
    ax.set_aspect("equal")
    ax.set_xlabel("metres (W)", fontsize=7, color="#555555")
    ax.set_ylabel("metres (D)", fontsize=7, color="#555555")
    ax.tick_params(labelsize=6, colors="#777777")
    for spine in ax.spines.values():
        spine.set_visible(False)
    ax.grid(False)

    # Title
    gid   = entry.get("graph_id", "")
    typo  = entry.get("typology", "")
    title = f"{typo.capitalize()} · {gid}" if gid else typo.capitalize()
    ax.set_title(title, fontsize=8, color="#333333", pad=4)

    # Legend patch per function category that appears in this plan
    seen_fc: dict[str, str] = {}
    for rid in rooms_m:
        m = meta.get(rid, {})
        fc = m.get("function", "")
        if fc and fc not in seen_fc:
            seen_fc[fc] = m.get("color", _FALLBACK_COLOR)

    if seen_fc:
        legend_patches = [
            mpatches.Patch(facecolor=_hex_to_mpl(col), edgecolor="#777777",
                           linewidth=0.8, label=fc.capitalize())
            for fc, col in seen_fc.items()
        ]
        ax.legend(
            handles=legend_patches,
            loc="lower right",
            fontsize=5.5,
            framealpha=0.8,
            edgecolor="#BBBBBB",
            ncol=min(len(legend_patches), 3),
        )

    # ── Export to PNG bytes ───────────────────────────────────────────────────
    fig.tight_layout(pad=0.4)
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=dpi, bbox_inches="tight",
                facecolor=fig.get_facecolor())
    plt.close(fig)
    buf.seek(0)
    return buf.read()
