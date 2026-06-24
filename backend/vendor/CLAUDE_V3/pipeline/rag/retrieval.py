"""Deterministic envelope retrieval — the thesis-faithful core of the RAG.

Given a typology label + footprint properties (area, beds, aspect, shape), return the
best-fitting CURATED graphs by scoring each candidate's `applicability_envelope`. No
LLM, no learned model: every returned graph is a cited theory extraction, so the
output stays fully traceable.

CONSUMPTION RULE enforced here: only `floor_scope == 'single_floor'` graphs are
retrievable for generation; the multi-floor E-series is never returned.

Public API
----------
retrieve(entries, typology, area_m2, bed_count=None, aspect_ratio=None,
         shape=None, k=3) -> [ {graph_id, entry, score, detail} ]   (best first)
"""

from __future__ import annotations


def _band_score(x, lo, hi) -> float:
    """1.0 at the band centre, 0.5 at its edges, decaying below 0.5 outside it.
    Returns a neutral 0.5 when the value is unknown or the band is undefined."""
    if x is None or (lo in (None, 0) and hi in (None, 0)):
        return 0.5
    if lo <= x <= hi:
        mid, half = (lo + hi) / 2, max((hi - lo) / 2, 1e-6)
        return 1.0 - 0.5 * abs(x - mid) / half
    d = (lo - x) if x < lo else (x - hi)
    return max(0.0, 0.5 - d / max(hi - lo, 1e-6))


def _inside(x, lo, hi) -> bool:
    return x is not None and lo is not None and hi is not None and lo <= x <= hi


def score_entry(entry: dict, area_m2: float, bed_count=None,
                aspect_ratio=None, shape=None) -> dict:
    """Weighted envelope-fit score in ~[0,1] plus a per-dimension detail dict."""
    env = entry.get("applicability_envelope", {})
    area = env.get("area_m2", {})
    beds = env.get("bed_count", {})
    asp = env.get("aspect_ratio", {})
    shapes = env.get("footprint_shape", [])

    parts = {"area": (_band_score(area_m2, area.get("min"), area.get("max")), 0.50)}
    detail = {"area_inside": _inside(area_m2, area.get("min"), area.get("max"))}
    if bed_count is not None:
        parts["beds"] = (_band_score(bed_count, beds.get("min"), beds.get("max")), 0.30)
        detail["beds_inside"] = _inside(bed_count, beds.get("min"), beds.get("max"))
    if aspect_ratio is not None:
        parts["aspect"] = (_band_score(aspect_ratio, asp.get("min"), asp.get("max")), 0.12)
        detail["aspect_inside"] = _inside(aspect_ratio, asp.get("min"), asp.get("max"))
    if shape is not None:
        parts["shape"] = (1.0 if shape in shapes else 0.3, 0.08)
        detail["shape_match"] = shape in shapes

    wsum = sum(w for _, w in parts.values())
    score = sum(s * w for s, w in parts.values()) / wsum if wsum else 0.0
    detail["per_dimension"] = {k: round(s, 3) for k, (s, _) in parts.items()}
    return {"score": round(score, 4), "detail": detail}


def retrieve(entries: list[dict], typology: str, area_m2: float, bed_count=None,
             aspect_ratio=None, shape=None, k: int = 3) -> list[dict]:
    """Rank single-floor graphs of the given typology by envelope fit. Best first."""
    cands = [e for e in entries
             if e.get("typology", "").lower() == typology.lower()
             and e.get("floor_scope") == "single_floor"]
    ranked = []
    for e in cands:
        sd = score_entry(e, area_m2, bed_count, aspect_ratio, shape)
        ranked.append({"graph_id": e["graph_id"], "entry": e,
                       "score": sd["score"], "detail": sd["detail"]})
    ranked.sort(key=lambda r: r["score"], reverse=True)
    return ranked[:k]


if __name__ == "__main__":
    from .. import validation as V
    corpus = V.load_corpus()
    demos = [
        ("existenzminimum", 54, 3.5, None, None),
        ("existenzminimum", 70, 4.5, None, None),
        ("existenzminimum", 84, None, None, None),
        ("haussmannian", 120, None, 1.4, "rectangle"),
    ]
    for typ, a, b, ar, sh in demos:
        top = retrieve(corpus, typ, a, b, ar, sh, k=3)
        q = f"{typ} area={a}" + (f" beds={b}" if b else "")
        print(f"\nquery: {q}")
        for r in top:
            print(f"  {r['score']:.3f}  {r['graph_id']}  {r['detail'].get('per_dimension')}")
