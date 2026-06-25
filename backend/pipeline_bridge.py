"""Pipeline bridge — exposes the reused pipeline callables to the APP backend.

The architectural pipeline ships as three self-contained packages vendored under
``APP/backend/vendor/`` so the app runs from a plain clone:

    mesh3d      image → 3D mesh (Hunyuan) + floor slicing
    classifier  CLIP zero-shot typology classification
    graphrag    the Graph-RAG core: footprint, retrieve, solve, build 3D, render

The rest of the backend imports everything from this one module:

    from pipeline_bridge import footprint_from_mesh, solve, retrieve, ...
"""

from __future__ import annotations

import sys
from pathlib import Path

# ── Put the vendored packages on sys.path ────────────────────────────────────
# `graphrag` is inserted LAST so it ends up FIRST on sys.path: its `pipeline`
# subpackage must win over mesh3d's when resolving a bare `import pipeline`.
_VENDOR = Path(__file__).resolve().parent / "vendor"
if str(_VENDOR) not in sys.path:
    sys.path.insert(0, str(_VENDOR))
for _subdir in ("mesh3d", "classifier", "graphrag"):
    _p = str(_VENDOR / _subdir)
    if _p not in sys.path:
        sys.path.insert(0, _p)

# ── graphrag: footprint / validation / standards / solver / rag ──────────────
from pipeline.footprint import (            # type: ignore[import]
    footprint_from_mesh,
    footprint_from_dims,
    rescale_to_area,
    floors_from_mesh,
)
from pipeline.validation import (           # type: ignore[import]
    load_corpus,
    single_floor,
    load_entry,
    validate_entry,
)
from pipeline.standards import (            # type: ignore[import]
    min_width_for,
    min_width_table,
    MIN_DOOR_M,
)
from pipeline.solver.layout_solver import ( # type: ignore[import]
    solve,
    validate_layout,
    rect_adjacency,
    shared_wall_m,
)
from pipeline.solver.builder3d import (     # type: ignore[import]
    node_meta_from_entry,
    build_geometry,
    adjacency_graph,
    door_segments,
    door_geometry,
    access_graph,
)
from pipeline.rag.retrieval import (        # type: ignore[import]
    retrieve,
    score_entry,
)
from pipeline.rag.explain import (          # type: ignore[import]
    template_explanation,
    build_llm,
    explain_choice,
)

# ── classifier: CLIP typology classification ─────────────────────────────────
# numpy + Pillow load eagerly (both in requirements); open-clip-torch / torch are
# imported lazily on first classify call, so this import is light. Degrade
# gracefully if the package or its light deps are unavailable.
try:
    from classifier.pipeline.typology_classifier import (  # type: ignore[import]
        classify_typology,
        classify_from_path,
    )
except Exception as _e:  # pragma: no cover - graceful degradation
    import warnings
    warnings.warn(
        f"pipeline_bridge: CLIP classifier unavailable ({_e}); "
        "classify_typology / classify_from_path will raise on use.",
        ImportWarning,
        stacklevel=2,
    )

    def classify_typology(*_a, **_kw):    # type: ignore[no-redef]
        raise ImportError("classify_typology unavailable; check the 'classifier' package + open-clip-torch")

    def classify_from_path(*_a, **_kw):   # type: ignore[no-redef]
        raise ImportError("classify_from_path unavailable; check the 'classifier' package + open-clip-torch")

# ── mesh3d: Hunyuan image → mesh ─────────────────────────────────────────────
from mesh3d.pipeline.hunyuan_client import (  # type: ignore[import]
    generate_mesh,
    submit_job,
    poll_job,
    download_result,
)

# ── graphrag: visualizations/plot_graph.py ───────────────────────────────────
# CLI-primary module that also exposes build_graph(entry) + render(G, entry).
# Loaded by file path so callers never need to import matplotlib/networkx.
import importlib.util as _ilu

_pg_path = _VENDOR / "graphrag" / "visualizations" / "plot_graph.py"
_pg_spec = _ilu.spec_from_file_location("_plot_graph", _pg_path)
_pg_mod  = _ilu.module_from_spec(_pg_spec)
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
