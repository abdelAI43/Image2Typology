"""Pipeline bridge — exposes the reused V3/V2/V1 callables to the APP backend.

This module adds the three pipeline dirs to sys.path and re-exports the public
symbols the tracks depend on. The rest of the backend does:

    from pipeline_bridge import footprint_from_mesh, solve, retrieve, ...

Nothing else in the backend imports from CLAUDE_V3/V2/CLAUDE directly.

Import notes (symbols whose path or name differed from the original spec are
marked with NOTE):
  - plot_graph.render: the spec said "find the public entry point". The module
    is CLI-only but exposes `render(G, entry) -> Figure` as its public drawing
    function and `build_graph(entry) -> nx.Graph` as the graph constructor.
    Both are re-exported; the combined `plot_entry` convenience wrapper is added
    here so callers never need to import networkx.
  - hunyuan_client: generate_mesh, submit_job, poll_job, download_result all
    confirmed present.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

# ── Locate the pipeline roots (CLAUDE / CLAUDE_V2 / CLAUDE_V3) ────────────────
# Two layouts are supported so the app runs both inside the full thesis tree AND
# as a standalone clone of APP/:
#   • dev tree   → the live packages sit one level above APP/ (….../code)
#   • clone      → a self-contained copy is vendored at APP/backend/vendor/
# Prefer the live tree when present (so ongoing edits to CLAUDE_V3 are picked up);
# otherwise use the vendored copy. APP_VENDOR_ONLY=1 forces the vendored copy —
# used to verify the standalone clone is complete.
_HERE   = Path(__file__).resolve().parent       # .../APP/backend
_VENDOR = _HERE / "vendor"
_LEGACY = _HERE.parents[1]                       # parent of APP/ (the 'code' tree in dev)

if os.getenv("APP_VENDOR_ONLY") == "1":
    _REPO_ROOT = _VENDOR
elif (_LEGACY / "CLAUDE_V3" / "pipeline").is_dir():
    _REPO_ROOT = _LEGACY
else:
    _REPO_ROOT = _VENDOR

# Insert in reverse priority order so highest-priority ends up at index 0.
# CLAUDE_V3 must come first (its `pipeline` package shadows CLAUDE/pipeline).
# CLAUDE goes last so it doesn't shadow CLAUDE_V3's `pipeline`.
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))
for _subdir in ("CLAUDE", "CLAUDE_V2", "CLAUDE_V3"):
    _p = str(_REPO_ROOT / _subdir)
    if _p not in sys.path:
        sys.path.insert(0, _p)


# ── V3 pipeline/footprint.py ─────────────────────────────────────────────────
from pipeline.footprint import (            # type: ignore[import]
    footprint_from_mesh,
    footprint_from_dims,
    rescale_to_area,
    floors_from_mesh,
)

# ── V3 pipeline/validation.py ────────────────────────────────────────────────
from pipeline.validation import (           # type: ignore[import]
    load_corpus,
    single_floor,
    load_entry,
    validate_entry,
)

# ── V3 pipeline/standards.py ─────────────────────────────────────────────────
from pipeline.standards import (            # type: ignore[import]
    min_width_for,
    min_width_table,
    MIN_DOOR_M,
)

# ── V3 pipeline/solver/layout_solver.py ──────────────────────────────────────
from pipeline.solver.layout_solver import ( # type: ignore[import]
    solve,
    validate_layout,
    rect_adjacency,
    shared_wall_m,
)

# ── V3 pipeline/solver/builder3d.py ──────────────────────────────────────────
from pipeline.solver.builder3d import (     # type: ignore[import]
    node_meta_from_entry,
    build_geometry,
    adjacency_graph,
    door_segments,
    door_geometry,
    access_graph,
)

# ── V3 pipeline/rag/retrieval.py ─────────────────────────────────────────────
from pipeline.rag.retrieval import (        # type: ignore[import]
    retrieve,
    score_entry,
)

# ── V3 pipeline/rag/explain.py ───────────────────────────────────────────────
from pipeline.rag.explain import (          # type: ignore[import]
    template_explanation,
    build_llm,
    explain_choice,
)

# ── V2 pipeline/typology_classifier.py ───────────────────────────────────────
# NOTE: CLAUDE_V2/pipeline imports from ..config (the V2 config) and uses
# relative imports, so we add CLAUDE_V2 to path and import the module directly.
import importlib.util as _ilu
import importlib as _il

_clf_path = _REPO_ROOT / "CLAUDE_V2" / "pipeline" / "typology_classifier.py"
_clf_spec = _ilu.spec_from_file_location("_v2_typology_classifier", _clf_path)
_clf_mod  = _ilu.module_from_spec(_clf_spec)

# Provide a minimal stub for the relative ..config import so lazy-loading works
# without pulling in the entire V2 package (CLIP is lazy-loaded anyway).
import types as _types
_v2_pkg = _types.ModuleType("_v2_pkg")
_v2_config = _types.ModuleType("_v2_pkg.config")
_v2_config.CLIP_MODEL_NAME  = "ViT-B-32"
_v2_config.CLIP_PRETRAINED  = "laion2b_s34b_b79k"
_v2_config.TYPOLOGY_PROMPTS = {}   # filled by V2 config at runtime if available
_v2_pkg.config = _v2_config
sys.modules.setdefault("_v2_pkg", _v2_pkg)
sys.modules.setdefault("_v2_pkg.config", _v2_config)

# Try the natural package import first (works if cwd or CLAUDE_V2 is on path)
try:
    from CLAUDE_V2.pipeline.typology_classifier import (  # type: ignore[import]
        classify_typology,
        classify_from_path,
    )
except Exception:
    # Fallback: load the file directly with its relative-import stub in place
    try:
        _clf_spec.loader.exec_module(_clf_mod)  # type: ignore[union-attr]
        classify_typology  = _clf_mod.classify_typology   # type: ignore[attr-defined]
        classify_from_path = _clf_mod.classify_from_path  # type: ignore[attr-defined]
    except Exception as _e:
        import warnings
        warnings.warn(
            f"pipeline_bridge: could not import CLIP classifier ({_e}). "
            "classify_typology / classify_from_path will raise on use.",
            ImportWarning,
            stacklevel=2,
        )

        def classify_typology(*_a, **_kw):    # type: ignore[no-redef]
            raise ImportError("classify_typology not available; check CLAUDE_V2 imports")

        def classify_from_path(*_a, **_kw):   # type: ignore[no-redef]
            raise ImportError("classify_from_path not available; check CLAUDE_V2 imports")


# ── V1 CLAUDE/pipeline/hunyuan_client.py ─────────────────────────────────────
from CLAUDE.pipeline.hunyuan_client import (  # type: ignore[import]
    generate_mesh,
    submit_job,
    poll_job,
    download_result,
)

# ── V3 visualizations/plot_graph.py ──────────────────────────────────────────
# The module is CLI-primary but exposes build_graph() + render() as the public
# drawing API.  We re-export both, plus a convenience wrapper plot_entry() that
# takes a raw entry dict and an output path.
import importlib.util as _ilu2

_pg_path = _REPO_ROOT / "CLAUDE_V3" / "visualizations" / "plot_graph.py"
_pg_spec = _ilu2.spec_from_file_location("_plot_graph", _pg_path)
_pg_mod  = _ilu2.module_from_spec(_pg_spec)
_pg_spec.loader.exec_module(_pg_mod)      # type: ignore[union-attr]

build_graph = _pg_mod.build_graph         # type: ignore[attr-defined]
render      = _pg_mod.render              # type: ignore[attr-defined]


def plot_entry(entry: dict, output_path: str) -> str:
    """Convenience: entry dict -> PNG saved to output_path. Returns the path."""
    import matplotlib.pyplot as plt
    G   = build_graph(entry)
    fig = render(G, entry)
    fig.savefig(output_path, dpi=160, bbox_inches="tight")
    plt.close(fig)
    return output_path


__all__ = [
    # footprint
    "footprint_from_mesh", "footprint_from_dims", "rescale_to_area", "floors_from_mesh",
    # validation
    "load_corpus", "single_floor", "load_entry", "validate_entry",
    # standards
    "min_width_for", "min_width_table", "MIN_DOOR_M",
    # solver
    "solve", "validate_layout", "rect_adjacency", "shared_wall_m",
    # builder3d
    "node_meta_from_entry", "build_geometry", "adjacency_graph",
    "door_segments", "door_geometry", "access_graph",
    # rag
    "retrieve", "score_entry",
    "template_explanation", "build_llm", "explain_choice",
    # CLIP classifier
    "classify_typology", "classify_from_path",
    # Hunyuan
    "generate_mesh", "submit_job", "poll_job", "download_result",
    # plot_graph
    "build_graph", "render", "plot_entry",
]
