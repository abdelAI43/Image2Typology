"""Universal habitability standards — the metric floor every dwelling shares.

These are NOT typological rules (the V2 mistake the V3 pivot rejected). They are
general building constants — minimum usable widths, door sizes — true of any dwelling
regardless of typology, the kind found in Neufert / building codes. The typological
graph still comes entirely from text; this module supplies the universal metric layer
that text-induced topology cannot. Keeping them here (one small table) is the whole
point: "text-induced topology + universal metrics -> realisable geometry".

Minimum widths are by `function_category` (the v5 enum), deliberately set to ABSOLUTE
minimums (the smallest viable member of each category), so the area_ratio bounds — not
this table — govern how large a room actually becomes. The table only rejects the
*unusable* cases (a 0.3 m corridor, a 0.8 m-wide bath).

`function_category` is intentionally coarse here; a finer per-room rule could live in
the schema later if a category proves too blunt (e.g. pantry vs kitchen, both
'service').
"""

from __future__ import annotations

# Minimum usable width (the SHORTER plan dimension), in metres, by function_category.
MIN_WIDTH_M: dict[str, float] = {
    "social":      2.4,   # living room / salon — needs a usable habitable width
    "private":     2.0,   # bedroom
    "service":     0.9,   # kitchen..pantry (area_ratio sizes the kitchen; 0.9 keeps pantries legal)
    "wellness":    1.2,   # bath / wc — a sub-1 m wet room is unusable
    "circulation": 0.9,   # corridor / stair — absolute minimum passage
    "transition":  0.9,   # entry hall / Diele / vestibule
    "outdoor":     0.8,   # loggia / balcony
}
DEFAULT_MIN_WIDTH_M = 0.9

# Doors (apertures on shared walls)
MIN_DOOR_M = 0.8        # a required adjacency needs a shared wall at least this long to host a door
DOOR_HEIGHT_M = 2.1

# How close (in metres) an entry node's edge must be to the footprint boundary to count
# as "on the perimeter" (i.e. the front door can reach the outside).
PERIMETER_TOL_M = 0.05


def min_width_for(function_category: str) -> float:
    """Minimum usable width (m) for a room of the given function_category."""
    return MIN_WIDTH_M.get(function_category, DEFAULT_MIN_WIDTH_M)


def min_width_table() -> dict[str, float]:
    """A copy of the table, for display in notebooks / the thesis."""
    return dict(MIN_WIDTH_M)
