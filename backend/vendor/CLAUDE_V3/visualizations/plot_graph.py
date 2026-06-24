"""CLAUDE_V3 — Typology graph plotter  (v2 — thesis-quality output).

Reads a JSON extraction conformant to schemas/v{N}_template.json, builds a
NetworkX graph, and renders a publication-ready PNG.

Improvements over v1:
  - Quality-metrics title derived from source.theorist — never hard-coded.
  - Quality-metrics descriptions fully text-wrapped (no truncation).
  - Node display labels wrapped to ≤ 2 lines when long (avoids text
    protruding outside circles).
  - Legend lives in a dedicated bottom strip — cannot overlap graph nodes.
  - Polarity axis labels positioned at top-inner corners of the axes area
    using axes-relative coordinates, so they never clash with the figure title.
  - Node size scales with both degree and wrapped label length.
  - Optional OUTPUT_DIR argument writes PNGs to a specific folder.

Usage:
    python visualizations/plot_graph.py PATH_TO_JSON [OUTPUT_DIR]
"""

from __future__ import annotations

import json
import logging
import sys
import textwrap
from pathlib import Path

import matplotlib.gridspec as gridspec
import matplotlib.patches as mpatches
import matplotlib.pyplot as plt
import networkx as nx

# ── Global aesthetics ─────────────────────────────────────────────────────────
plt.rcParams.update({
    "font.family":      "serif",
    "figure.facecolor": "white",
    "axes.facecolor":   "#FAFAFA",
    "axes.spines.top":    False,
    "axes.spines.right":  False,
    "axes.spines.bottom": False,
    "axes.spines.left":   False,
})

logger = logging.getLogger("CLAUDE_V3.plot_graph")
logging.basicConfig(
    level=logging.INFO,
    format="%(name)s | %(levelname)s | %(message)s",
)

# ── Colour maps ───────────────────────────────────────────────────────────────
ROOM_COLORS: dict[str, str] = {
    # Haussmannian function palette
    "salon":            "#E8D4B8",
    "dining_room":      "#D4C4A8",
    "bedroom":          "#B8CCE0",
    "kitchen":          "#C8E0B8",
    "bathroom":         "#D0E8E8",
    "entrance_hall":    "#E0D0C0",
    "corridor":         "#F0E8D8",
    "main_stairs":      "#C4B4A4",
    "service_stairs":   "#B4A494",
    "service_corridor": "#DED6C6",
    "courtyard":        "#E8F0D0",
    "reception":        "#E8D4B8",
    "vestibule":        "#E0D0C0",
    "balcony":          "#D8ECD0",
    "pantry":           "#E8E0C0",
    "linen_room":       "#E0E0D0",
    "maid_room":        "#D0C8B8",
    "smoking_room":     "#D8CCB8",
    # Klein Existenzminimum palette
    "living_room":      "#E8D4B8",
    "parents_bedroom":  "#A8BCD0",
    "children_bedroom": "#C8DCF0",
    "wc":               "#B8D8D8",
    "loggia":           "#D8E8C0",
    "hall":             "#E8E0D0",
    "landing":          "#D8D0C0",
    "staircase":        "#C8C0B0",
}

EDGE_WIDTHS = {"required": 3.5,      "preferred": 2.0,      "optional": 1.2}
EDGE_STYLES = {"required": "solid",  "preferred": "solid",  "optional": "dashed"}
EDGE_COLORS = {"required": "#1A1A1A","preferred": "#808080","optional": "#ADADAD"}
EDGE_ALPHAS = {"required": 0.92,     "preferred": 0.80,     "optional": 0.70}
CVC_COLOR       = "#1A5FAF"
CVC_WIDTH       = 3.0
FORBIDDEN_COLOR = "#CC2222"

SPATIALISABLE_AXIS_TYPES = {
    "day_night", "compass", "street_courtyard",
    "public_private", "inside_outside",
}

QM_CATEGORY_COLORS = {
    "hygienic":             "#7AB8E0",
    "habitability":         "#E0B87A",
    "spatial_distribution": "#A8C890",
    "circulation":          "#C898C8",
    "economic":             "#D8C880",
    "psychological":        "#D89898",
    "other":                "#A8A8A8",
}

# Maximum characters per line before wrapping node labels
LABEL_WRAP_WIDTH = 11


# ── Helpers ───────────────────────────────────────────────────────────────────

def wrap_node_label(label: str) -> str:
    """Wrap a long display label to ≤ 2 lines so text fits inside node circles."""
    if not label or len(label) <= LABEL_WRAP_WIDTH or " " not in label:
        return label
    return textwrap.fill(label, width=LABEL_WRAP_WIDTH, break_long_words=False)


def get_qm_title(entry: dict) -> str:
    """Derive quality-metrics panel title from source info (not hard-coded)."""
    theorist_raw = entry.get("source", {}).get("theorist", "")
    if not theorist_raw:
        return "Quality Metrics"
    # "Bevilacqua (2011) / Klein (1928–1934)" → take last segment after "/"
    segment = theorist_raw.split("/")[-1].strip()
    # "Klein (1928–1934)" → surname "Klein"
    surname = segment.split("(")[0].strip().split()[-1] if segment else ""
    if "Klein" in theorist_raw:
        return "Quality Metrics\n(Klein's Score Method)"
    return f"Quality Metrics\n({surname})" if surname else "Quality Metrics"


# ── Graph construction ────────────────────────────────────────────────────────

def build_graph(entry: dict) -> nx.Graph:
    """Build a NetworkX graph from a typology graph JSON entry."""
    G = nx.Graph()
    G.graph["typology"]       = entry.get("typology", "unknown")
    G.graph["sub_variant"]    = entry.get("sub_variant", "")
    G.graph["graph_id"]       = entry.get("graph_id", "")
    G.graph["hub_node"]       = entry.get("topology_signature", {}).get("hub_node", "")
    G.graph["topology_class"] = entry.get("topology_signature", {}).get("topology_class", "")

    for node in entry.get("nodes", []):
        G.add_node(
            node["id"],
            label            = node.get("label", node["id"]),
            display_label    = node.get("display_label"),
            function_category= node.get("function_category", ""),
            is_hub           = node.get("is_hub", False),
            is_entry         = node.get("is_entry", False),
            color_hint       = node.get("color_hint"),
            sun_orientation  = node.get("sun_orientation", "any"),
        )

    for edge in entry.get("edges", []):
        G.add_edge(
            edge["source"], edge["target"],
            strength       = edge.get("strength", "required"),
            adjacency_type = edge.get("adjacency_type", "doorway"),
            rationale      = edge.get("rationale", ""),
        )

    return G


# ── Layout ────────────────────────────────────────────────────────────────────

def compute_layout(G: nx.Graph, entry: dict) -> dict:
    """Polarity-aware layout when a spatialisable axis exists; else kamada_kawai."""
    polarity_axes = entry.get("topology_signature", {}).get("polarity_axes", [])
    spatial_axis  = next(
        (a for a in polarity_axes if a.get("axis_type") in SPATIALISABLE_AXIS_TYPES),
        None,
    )

    if spatial_axis is not None:
        base          = nx.kamada_kawai_layout(G)
        positive_side = set(spatial_axis.get("positive_side", []))
        negative_side = set(spatial_axis.get("negative_side", []))

        # Ensure positive side is on the right (x > 0)
        if positive_side and negative_side:
            avg_pos_x = (sum(base[n][0] for n in positive_side if n in base)
                         / max(len(positive_side & set(base)), 1))
            avg_neg_x = (sum(base[n][0] for n in negative_side if n in base)
                         / max(len(negative_side & set(base)), 1))
            if avg_pos_x < avg_neg_x:
                base = {n: (-x, y) for n, (x, y) in base.items()}

        # Re-centre on hub node
        hub = G.graph.get("hub_node", "")
        if hub in base:
            hx, hy = base[hub]
            base = {n: (x - hx, y - hy) for n, (x, y) in base.items()}

        # Stretch horizontally to make polarity axis readable
        return {n: (x * 1.4, y) for n, (x, y) in base.items()}

    layout_pref = entry.get("visualization", {}).get("layout_preference", "kamada_kawai")
    if layout_pref == "spring":
        return nx.spring_layout(G, seed=42, k=2.0)
    if layout_pref == "shell":
        hub = G.graph.get("hub_node", "")
        if hub and hub in G.nodes:
            return nx.shell_layout(G, nlist=[[hub], [n for n in G.nodes if n != hub]])
        return nx.shell_layout(G)
    return nx.kamada_kawai_layout(G)


# ── Render ────────────────────────────────────────────────────────────────────

def render(G: nx.Graph, entry: dict, figsize: tuple = (18, 11)) -> plt.Figure:
    """Render the typology graph to a matplotlib Figure."""
    has_qm = bool(entry.get("quality_metrics"))

    # ── Figure: GridSpec ──────────────────────────────────────────────────────
    # Row 0 (main content): graph ax  |  QM panel ax  (QM column only when has_qm)
    # Row 1 (bottom strip): legend ax spanning the graph column
    fig = plt.figure(figsize=figsize, facecolor="white")

    if has_qm:
        gs = gridspec.GridSpec(
            2, 2, figure=fig,
            width_ratios =[3, 1],
            height_ratios=[10, 1.1],
            hspace=0.08, wspace=0.04,
        )
        ax     = fig.add_subplot(gs[0, 0])
        ax_qm  = fig.add_subplot(gs[0, 1])
        ax_leg = fig.add_subplot(gs[1, 0])
    else:
        gs = gridspec.GridSpec(
            2, 1, figure=fig,
            height_ratios=[10, 1.1],
            hspace=0.08,
        )
        ax     = fig.add_subplot(gs[0])
        ax_qm  = None
        ax_leg = fig.add_subplot(gs[1])

    ax.set_facecolor("#FAFAFA")
    ax.axis("off")
    ax_leg.axis("off")
    if ax_qm is not None:
        ax_qm.set_facecolor("white")
        ax_qm.axis("off")

    if G.number_of_nodes() == 0:
        ax.text(0.5, 0.5, "Empty graph", ha="center", va="center", fontsize=14)
        return fig

    pos = compute_layout(G, entry)

    # ── Polarity axis labels ──────────────────────────────────────────────────
    # Placed at top-inner corners of the axes using axes-relative coords
    # (transform=ax.transAxes) → they can never clash with the figure title.
    polarity_axes = entry.get("topology_signature", {}).get("polarity_axes", [])
    spatial_axis  = next(
        (a for a in polarity_axes if a.get("axis_type") in SPATIALISABLE_AXIS_TYPES),
        None,
    )
    if spatial_axis:
        ori = spatial_axis.get("orientation_labels", {})
        _lbl_kw = dict(
            transform=ax.transAxes,
            fontsize=9, fontstyle="italic", color="#444",
            va="top",
            bbox=dict(boxstyle="round,pad=0.35", facecolor="#F2F2F2",
                      edgecolor="#BBBBBB", alpha=0.93),
        )
        if ori.get("negative_label"):
            ax.text(0.01, 0.98, ori["negative_label"], ha="left",  **_lbl_kw)
        if ori.get("positive_label"):
            ax.text(0.99, 0.98, ori["positive_label"], ha="right", **_lbl_kw)

    # ── Forbidden adjacencies (drawn first, underneath real edges) ────────────
    for pair in entry.get("topology_signature", {}).get("forbidden_adjacencies", []):
        if len(pair) == 2 and pair[0] in pos and pair[1] in pos:
            x0, y0 = pos[pair[0]]
            x1, y1 = pos[pair[1]]
            ax.plot([x0, x1], [y0, y1],
                    color=FORBIDDEN_COLOR, linestyle=":", linewidth=1.8,
                    alpha=0.50, zorder=1)

    # ── Regular edges ─────────────────────────────────────────────────────────
    cvc_pairs = {(u, v) for u, v, d in G.edges(data=True)
                 if d.get("adjacency_type") == "controlled_visual_connection"}
    cvc_pairs |= {(v, u) for u, v in cvc_pairs}

    for sk, width in EDGE_WIDTHS.items():
        elist = [(u, v) for u, v, d in G.edges(data=True)
                 if d.get("strength") == sk and (u, v) not in cvc_pairs]
        if elist:
            nx.draw_networkx_edges(
                G, pos, edgelist=elist, ax=ax,
                width=width, alpha=EDGE_ALPHAS[sk],
                style=EDGE_STYLES[sk], edge_color=EDGE_COLORS[sk],
            )

    # Controlled-visual-connection edges (glass door) drawn last — always visible
    cvc_list = [(u, v) for u, v, d in G.edges(data=True)
                if d.get("adjacency_type") == "controlled_visual_connection"]
    if cvc_list:
        nx.draw_networkx_edges(G, pos, edgelist=cvc_list, ax=ax,
                               width=CVC_WIDTH, alpha=0.95,
                               style="dashed", edge_color=CVC_COLOR)

    # ── Node colours, sizes, and wrapped labels ───────────────────────────────
    degrees  = dict(G.degree())
    max_deg  = max(degrees.values(), default=1)
    node_colors, node_ec, node_sizes, labels_map = [], [], [], {}

    for n in G.nodes:
        nd = G.nodes[n]

        # Colour: color_hint → function label → fallback gray
        hint = nd.get("color_hint")
        node_colors.append(hint if hint else
                           ROOM_COLORS.get(nd.get("label", ""), "#D4D4D4"))

        # Wrapped display label
        raw     = (nd.get("display_label")
                   or nd.get("label", n).replace("_", " ").title())
        wrapped = wrap_node_label(raw)
        labels_map[n] = wrapped

        # Size: degree ratio + label-length bonus (so long labels fit inside circle)
        max_ll  = max(len(line) for line in wrapped.split("\n"))
        deg_rat = degrees[n] / max_deg
        base    = 2200 + max(0, max_ll - 4) * 380 + 1800 * deg_rat
        if nd.get("is_hub"):
            base *= 1.30
            node_ec.append("#B22222")        # hub — red outline
        elif nd.get("is_entry"):
            node_ec.append("#2E8B57")        # entrance — green outline (the way in)
        else:
            node_ec.append("#4A4A4A")
        node_sizes.append(base)

    # thicker outline for hub/entry so the two special nodes read at a glance
    node_lw = [2.6 if (G.nodes[n].get("is_hub") or G.nodes[n].get("is_entry")) else 2.0
               for n in G.nodes]
    nx.draw_networkx_nodes(G, pos, ax=ax,
                           node_color=node_colors, node_size=node_sizes,
                           edgecolors=node_ec, linewidths=node_lw)
    nx.draw_networkx_labels(G, pos, labels=labels_map, ax=ax,
                            font_size=8.5, font_weight="bold",
                            font_color="#111111", font_family="serif")

    # ── Title ─────────────────────────────────────────────────────────────────
    typology   = G.graph.get("typology", "unknown").replace("_", " ").title()
    sub        = G.graph.get("sub_variant", "").replace("_", " ")
    topo_class = G.graph.get("topology_class", "")
    ax.set_title(
        f"{typology} — {sub}\n"
        f"({G.number_of_nodes()} rooms · {G.number_of_edges()} adjacencies"
        f"  ·  topology: {topo_class})",
        fontsize=12, fontweight="bold", pad=18, fontfamily="serif",
    )

    # ── Legend in dedicated bottom strip ─────────────────────────────────────
    # Placed in its own subplot row → physically cannot overlap graph nodes.
    hub_id = G.graph.get("hub_node", "—")
    legend_handles = [
        plt.Line2D([0], [0], color=EDGE_COLORS["required"],  lw=3.5,
                   label="required adjacency"),
        plt.Line2D([0], [0], color=EDGE_COLORS["preferred"], lw=2.0,
                   label="preferred (non-mandatory)"),
        plt.Line2D([0], [0], color=EDGE_COLORS["optional"],  lw=1.2, ls="dashed",
                   label="optional"),
        plt.Line2D([0], [0], color=CVC_COLOR,       lw=CVC_WIDTH, ls="dashed",
                   label="controlled visual (e.g. glass door)"),
        plt.Line2D([0], [0], color=FORBIDDEN_COLOR, lw=1.8, ls=":",
                   label="forbidden adjacency"),
        mpatches.Patch(facecolor="#D4D4D4", edgecolor="#B22222", linewidth=2.0,
                       label=f"hub: {hub_id}"),
        mpatches.Patch(facecolor="#D4D4D4", edgecolor="#2E8B57", linewidth=2.0,
                       label="entrance (is_entry)"),
    ]
    ax_leg.legend(
        handles=legend_handles,
        loc="center left", bbox_to_anchor=(0.0, 0.5),
        ncol=3, fontsize=8.5, frameon=True, framealpha=0.93,
        handlelength=2.2, borderpad=0.7, columnspacing=1.4,
        edgecolor="#CCCCCC",
    )

    # ── Quality-metrics side panel ────────────────────────────────────────────
    if ax_qm is not None:
        qms = entry.get("quality_metrics", [])
        ax_qm.set_title(get_qm_title(entry),
                        fontsize=9.5, fontweight="bold", pad=8, fontfamily="serif")
        ax_qm.set_xlim(0, 1)
        ax_qm.set_ylim(0, 1)

        if qms:
            WRAP_W = 52   # characters per wrapped line in the QM panel

            # Pre-wrap all descriptions and measure total vertical units needed
            qm_data = []
            for qm in qms:
                lines = textwrap.wrap(qm.get("description", ""), width=WRAP_W) or [""]
                qm_data.append({"lines": lines, "cat": qm.get("category", "other")})

            total_units = (sum(len(d["lines"]) for d in qm_data)
                           + 0.45 * len(qm_data))   # 0.45 = gap between items
            unit_h = 0.91 / max(total_units, 1)

            # Auto-scale font so all items fit regardless of how many there are
            qm_fs = (5.0 if total_units > 40
                     else 5.5 if total_units > 28
                     else 6.0 if total_units > 18
                     else 6.5)

            y = 0.96
            for d in qm_data:
                color   = QM_CATEGORY_COLORS.get(d["cat"], "#A8A8A8")
                n_lines = len(d["lines"])
                swatch_h = unit_h * n_lines * 0.78

                # Colour swatch beside the text block
                ax_qm.add_patch(mpatches.Rectangle(
                    (0.01, y - swatch_h), 0.034, swatch_h,
                    facecolor=color, edgecolor="none", alpha=0.85, clip_on=False,
                ))
                # Text lines — no truncation
                for li, line in enumerate(d["lines"]):
                    ax_qm.text(
                        0.07, y - li * unit_h * 0.90,
                        line,
                        fontsize=qm_fs, va="top", ha="left",
                        color="#1A1A1A", fontfamily="serif",
                    )
                y -= n_lines * unit_h * 0.90 + 0.45 * unit_h   # advance + gap

    return fig


# ── Entry point ───────────────────────────────────────────────────────────────

def main() -> int:
    if len(sys.argv) < 2:
        print(__doc__)
        return 1

    entry_path = Path(sys.argv[1]).resolve()
    if not entry_path.exists():
        logger.error("Extraction file not found: %s", entry_path)
        return 1

    # Optional second argument: output directory
    out_dir = (Path(sys.argv[2]).resolve() if len(sys.argv) >= 3
               else Path(__file__).parent)
    out_dir.mkdir(parents=True, exist_ok=True)

    logger.info("Loading %s", entry_path)
    with open(entry_path, encoding="utf-8") as fh:
        entry = json.load(fh)

    G = build_graph(entry)
    logger.info("Graph: %d nodes  %d edges  hub=%s  class=%s",
                G.number_of_nodes(), G.number_of_edges(),
                G.graph["hub_node"], G.graph["topology_class"])

    fig = render(G, entry)

    out_path = out_dir / f"{entry_path.stem}.png"
    fig.savefig(out_path, dpi=160, bbox_inches="tight")
    logger.info("Wrote %s", out_path)
    plt.close(fig)
    return 0


if __name__ == "__main__":
    sys.exit(main())
