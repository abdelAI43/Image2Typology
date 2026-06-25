"""Explain a retrieval result in natural language.

The LLM here NEVER picks or edits a graph — `retrieval.retrieve()` has already made
the deterministic, cited choice. This module only narrates *why* that graph fits, for
the demo and the thesis figures.

Two modes:
  * `template_explanation` — deterministic, dependency-free, always available. Cites
    the query, the envelope bounds it falls inside, the topology, and the source.
  * LLM narration (opt-in, `use_llm=True`) — a fluent paragraph via TopologicPy's
    `LLM.ByParameters` + `LLM.Prompt`. Falls back to the template if no provider /
    key is configured, so the pipeline never depends on an LLM to produce output.

Public API
----------
template_explanation(query, result, runner_up=None) -> str
build_llm(provider=None, model=None)                -> llm | None
explain_choice(query, result, runner_up=None, use_llm=False, llm=None) -> str
"""

from __future__ import annotations

import os


def _fmt_query(q: dict) -> str:
    bits = [f"{q['typology']}"]
    if q.get("area_m2") is not None:
        bits.append(f"area {q['area_m2']:g} m²")
    if q.get("bed_count") is not None:
        bits.append(f"{q['bed_count']:g} beds")
    if q.get("aspect_ratio") is not None:
        bits.append(f"aspect {q['aspect_ratio']:g}")
    if q.get("shape"):
        bits.append(str(q["shape"]))
    return ", ".join(bits)


def template_explanation(query: dict, result: dict, runner_up: dict | None = None) -> str:
    """Deterministic, citation-grounded explanation (no LLM)."""
    e = result["entry"]
    env = e.get("applicability_envelope", {})
    area, beds = env.get("area_m2", {}), env.get("bed_count", {})
    ts = e.get("topology_signature", {})
    src = e.get("source", {})
    d = result.get("detail", {})

    inside_bits = []
    if d.get("area_inside") and area:
        inside_bits.append(f"area {query.get('area_m2'):g} m2 in [{area.get('min'):g}, {area.get('max'):g}]")
    if d.get("beds_inside") and beds:
        inside_bits.append(f"{query.get('bed_count'):g} beds in [{beds.get('min'):g}, {beds.get('max'):g}]")
    fit = ("; ".join(inside_bits) if inside_bits
           else "nearest available envelope (query falls outside the published ranges)")

    topo = ts.get("topology_class", "?")
    summary = ts.get("topology_summary", "")
    # first real sentence (split on ". " so decimals like "3.5" are not cut)
    summary_short = (summary.split(". ")[0].rstrip(".") + ".") if summary else ""
    cite = f"{src.get('author', '?').split(';')[0]} - {src.get('work', '').split('(')[0].strip()}"
    if src.get("pages"):
        cite += f", pp. {src['pages'].split('(')[0].strip()}"

    lines = [
        f"Retrieved **{e.get('sub_variant', e['graph_id'])}** "
        f"({e.get('typology')}, score {result.get('score'):.2f}).",
        f"Fit: {fit}.",
        f"Topology: {topo}." + (f" {summary_short}" if summary_short else ""),
        f"Source: {cite}.",
    ]
    if runner_up:
        lines.append(f"Runner-up: {runner_up['entry'].get('sub_variant', runner_up['graph_id'])} "
                     f"(score {runner_up['score']:.2f}).")
    if not e.get("source", {}).get("human_reviewed", False):
        lines.append("_Note: graph is human_reviewed:false - provisional until reviewed._")
    return "\n".join(lines)


def build_llm(provider: str | None = None, model: str | None = None):
    """Build a TopologicPy LLM from environment, or return None if unavailable.

    Tries, in order: explicit provider; ANTHROPIC_API_KEY; OPENAI_API_KEY;
    DEEPSEEK_API_KEY; a local Ollama at OLLAMA_BASE_URL. Returns None on any failure
    so callers fall back to the template."""
    try:
        from topologicpy.LLM import LLM
    except Exception:
        return None

    attempts = []
    if provider:
        attempts.append((provider, os.environ.get(f"{provider.upper()}_API_KEY"), model, None))
    if os.environ.get("ANTHROPIC_API_KEY"):
        attempts.append(("anthropic", os.environ["ANTHROPIC_API_KEY"], model, None))
    if os.environ.get("OPENAI_API_KEY"):
        attempts.append(("openai", os.environ["OPENAI_API_KEY"], model, None))
    if os.environ.get("DEEPSEEK_API_KEY"):
        attempts.append(("deepseek", os.environ["DEEPSEEK_API_KEY"], model, None))
    if os.environ.get("OLLAMA_BASE_URL"):
        attempts.append(("ollama", None, model or "qwen3:8b", os.environ["OLLAMA_BASE_URL"]))

    for prov, key, mdl, base in attempts:
        try:
            llm = LLM.ByParameters(provider=prov, apiKey=key, model=mdl, baseURL=base,
                                   temperature=0.2, timeout=60, silent=True)
            return llm
        except Exception:
            continue
    return None


def explain_choice(query: dict, result: dict, runner_up: dict | None = None,
                   use_llm: bool = False, llm=None) -> str:
    """Explain why `result` was retrieved. Deterministic template by default; set
    `use_llm=True` to narrate with an LLM (falls back to the template if none)."""
    if not use_llm:
        return template_explanation(query, result, runner_up)

    llm = llm or build_llm()
    if llm is None:
        return template_explanation(query, result, runner_up)

    try:
        from topologicpy.LLM import LLM
        e = result["entry"]
        env = e.get("applicability_envelope", {})
        ts = e.get("topology_signature", {})
        facts = (
            f"Query: {_fmt_query(query)}.\n"
            f"Chosen graph: {e.get('sub_variant')} ({e.get('typology')}).\n"
            f"Applicability envelope: area {env.get('area_m2')}, beds {env.get('bed_count')}.\n"
            f"Topology: {ts.get('topology_class')}. {ts.get('topology_summary', '')[:400]}\n"
            f"Source: {e.get('source', {}).get('author', '')} — {e.get('source', {}).get('work', '')}.\n"
            f"Match score: {result.get('score')}."
        )
        prompt = (
            "You are explaining, to an architect, why a typology floor-plan graph was "
            "retrieved for a building. In 2–3 sentences, justify the match using the "
            "numbers and cite the source. Do not invent facts beyond those given.\n\n" + facts
        )
        text = LLM.Prompt(llm, prompt)
        return text.strip() if text else template_explanation(query, result, runner_up)
    except Exception:
        return template_explanation(query, result, runner_up)


if __name__ == "__main__":
    from .. import validation as V
    from . import retrieval as R
    corpus = V.load_corpus()
    q = {"typology": "existenzminimum", "area_m2": 54, "bed_count": 3.5}
    top = R.retrieve(corpus, **q, k=2)
    print(explain_choice(q, top[0], runner_up=top[1] if len(top) > 1 else None))
