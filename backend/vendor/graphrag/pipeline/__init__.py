"""graphrag pipeline — the Graph-RAG floor-plan generator.

Design rule: code in here READS the typology JSON graphs; it never encodes
typology rules. All typological knowledge lives in `graphrag/extractions/*.json`.

Submodules
----------
validation : schema + internal-consistency checks; canonical corpus loader.
solver     : layout_solver (graph -> room rectangles) + builder3d (rooms -> CellComplex).
rag        : retrieval (envelope match) + explain (LLM narration).
footprint  : mesh/dimensions -> Shapely footprint (wraps mesh3d's floor slicer).
"""
