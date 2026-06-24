"""Layout solver + 3D builder.

layout_solver : reads a typology graph's `layout_seed` and produces a clean,
                non-overlapping set of room rectangles that satisfy the graph's
                required/forbidden adjacencies and area_ratio bounds.
builder3d     : turns those rectangles into a TopologicPy CellComplex + adjacency
                graph for in-notebook 3D visualisation.
"""
