"""Schema + internal-consistency validation for v5 typology graph entries.

Lifts the inline checks from `extractions/_build_em_v5.py` (the builder) into a
reusable module so notebooks, tests, and the RAG loader all validate the same way.

Canonical corpus = the 8 EM_V5 graphs + the Haussmannian étage noble. Historical
versions (v2/v3/v4), the room_hub C2 sampler input, and the riad schema-test sketch
are intentionally excluded from the corpus loader.

Public API
----------
load_schema()                 -> dict
load_entry(path)              -> dict
corpus_paths()                -> [Path]            (the 9 canonical KB entries)
load_corpus()                 -> [dict]
single_floor(entries)         -> [dict]            (the 7 generatable graphs)
internal_consistency(entry)   -> [str]             (problem strings, [] = clean)
validate_entry(entry, schema) -> [str]
validate_corpus()             -> {graph_id: [str]} (run all checks on the 9)
"""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

_HERE = Path(__file__).resolve().parent          # .../CLAUDE_V3/pipeline
V3_ROOT = _HERE.parent                            # .../CLAUDE_V3
SCHEMA_PATH = V3_ROOT / "schemas" / "v5_master_template.json"
EXTRACTIONS = V3_ROOT / "extractions"
EM_V5_DIR = EXTRACTIONS / "EM_V5"
HAUSSMANNIAN = EXTRACTIONS / "haussmannian_etage_noble_v5.json"


# ── Loading ───────────────────────────────────────────────────────────────────

def load_schema(path: Path = SCHEMA_PATH) -> dict:
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def load_entry(path) -> dict:
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def corpus_paths() -> list[Path]:
    """The 9 canonical KB entries: 8 EM_V5 graphs + Haussmannian étage noble.

    Excludes historical c2_v2/v3/v4, the room_hub `existenzminimum_c2_v5_room_hub.json`
    (the M4 sampler's separate model), and `riad_sketch_v5.json` (a schema-test sketch).
    """
    paths = sorted(EM_V5_DIR.glob("*.json"))
    paths.append(HAUSSMANNIAN)
    return paths


def load_corpus() -> list[dict]:
    return [load_entry(p) for p in corpus_paths()]


def single_floor(entries: list[dict]) -> list[dict]:
    """The generatable subset: only `floor_scope == 'single_floor'` (CONSUMPTION RULE).

    multi_floor entries (E1, E2) are stored for family completeness but never
    retrieved-for-generation nor passed to the M4 solver.
    """
    return [e for e in entries if e.get("floor_scope") == "single_floor"]


# ── Internal consistency (lifted from _build_em_v5.py lines 645-675) ──────────

def internal_consistency(entry: dict) -> list[str]:
    """Structural checks that jsonschema cannot express (id resolution, hub degree,
    seed coverage/bounds). Returns a list of problem strings ([] == clean)."""
    probs: list[str] = []
    ts = entry.get("topology_signature", {})
    nodes = entry.get("nodes", [])
    nids = [n["id"] for n in nodes]
    nset = set(nids)

    # duplicate node ids
    for d in [k for k, v in Counter(nids).items() if v > 1]:
        probs.append(f"dup node {d}")

    # edges reference real nodes; accumulate degree
    deg: Counter = Counter()
    for e in entry.get("edges", []):
        for k in ("source", "target"):
            if e[k] not in nset:
                probs.append(f"edge ref {e[k]}")
        deg[e["source"]] += 1
        deg[e["target"]] += 1

    # hub degree within declared range
    hub = ts.get("hub_node")
    rng = ts.get("expected_hub_degree_range")
    if hub and rng and len(rng) == 2:
        lo, hi = rng
        if not (lo <= deg[hub] <= hi):
            probs.append(f"hub deg {deg[hub]} not in [{lo},{hi}]")

    # entrance: the dwelling must be enterable from outside (>=1 connected is_entry node)
    entry_ids = [n["id"] for n in nodes if n.get("is_entry")]
    if not entry_ids:
        probs.append("no is_entry node (dwelling has no entrance to the outside)")
    for eid in entry_ids:
        if deg.get(eid, 0) == 0:
            probs.append(f"entry node {eid} is not connected")

    def chk(ids, where):
        for i in ids:
            if i not in nset:
                probs.append(f"{where} ref {i}")

    for ch in ts.get("required_chains", []):
        chk(ch, "reqchain")
    for fa in ts.get("forbidden_adjacencies", []):
        chk(fa, "forbidden")
    for ax in ts.get("polarity_axes", []):
        chk(ax.get("positive_side", []), "pol+")
        chk(ax.get("negative_side", []), "pol-")
        chk(ax.get("variable_side", []), "polvar")

    # layout_seed: present for everything the solver consumes; check coverage + bounds
    seed = entry.get("layout_seed")
    if seed is not None:
        rooms = seed.get("rooms", [])
        sids = [r["id"] for r in rooms]
        chk(sids, "seed")
        miss, extra = nset - set(sids), set(sids) - nset
        if miss:
            probs.append(f"seed missing {sorted(miss)}")
        if extra:
            probs.append(f"seed extra {sorted(extra)}")
        for r in rooms:
            if not all(0 <= r[k] <= 1 for k in ("x_frac", "y_frac", "w_frac", "h_frac")):
                probs.append(f"seed frac oob {r['id']}")
            if r["x_frac"] + r["w_frac"] > 1.0001 or r["y_frac"] + r["h_frac"] > 1.0001:
                probs.append(f"seed bbox {r['id']}")

    return probs


def validate_entry(entry: dict, schema: dict | None = None) -> list[str]:
    """Full validation: jsonschema (if available) + internal consistency."""
    probs: list[str] = []
    if schema is None:
        schema = load_schema()
    try:
        import jsonschema
        try:
            jsonschema.validate(entry, schema)
        except Exception as e:  # noqa: BLE001 — surface the first schema error line
            probs.append("SCHEMA: " + str(e).splitlines()[0][:120])
    except ImportError:
        pass  # jsonschema not installed → skip formal check, keep consistency checks
    probs += internal_consistency(entry)
    return probs


def validate_corpus() -> dict[str, list[str]]:
    """Validate all 9 canonical entries. Returns {graph_id: problems}."""
    schema = load_schema()
    out: dict[str, list[str]] = {}
    for entry in load_corpus():
        out[entry.get("graph_id", "?")] = validate_entry(entry, schema)
    return out


if __name__ == "__main__":
    results = validate_corpus()
    total = sum(len(v) for v in results.values())
    print(f"{'graph_id':<42} status")
    print("-" * 70)
    for gid, probs in results.items():
        print(f"{gid:<42} {'OK' if not probs else 'FAIL: ' + '; '.join(probs)}")
    print("-" * 70)
    print(f"TOTAL PROBLEMS: {total} across {len(results)} entries")
