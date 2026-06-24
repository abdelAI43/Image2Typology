"""CLAUDE_V3 pipeline — reusable code for the V3 Graph-RAG floor-plan generator.

Design rule (PIPELINE_V3_GRAPH_RAG.md §14): code in here READS the typology JSON
graphs; it never encodes typology rules. All typological knowledge lives in
`CLAUDE_V3/extractions/*.json`.

Submodules
----------
validation : schema + internal-consistency checks; canonical corpus loader.
solver     : layout_solver (graph -> room rectangles) + builder3d (rooms -> CellComplex).
rag        : store (Kuzu) + retrieval (envelope match) + explain (LLM narration).
footprint  : mesh/dimensions -> Shapely footprint (wraps the V1 modules).
"""
