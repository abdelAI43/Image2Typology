"""Phase 2: Floor detection and polygon extraction.

Combines auto-detection from PIPELINE_PLAN.md with extraction from V3.
"""

import logging
import numpy as np
from scipy.signal import find_peaks
from shapely.ops import unary_union
from shapely.validation import make_valid
from .. import config

logger = logging.getLogger(__name__)


class FloorSelectionError(Exception):
    """Raised when no suitable base floor can be found automatically."""
    pass


def select_base_floor(floor_data: list) -> dict:
    """Select the most representative (canonical) base floor polygon.

    Picks a single-Polygon floor whose area is within 20% of the mean and
    whose centroid is closest to the average centroid of all candidates.

    Args:
        floor_data: List of floor data dicts from slice_all_floors.

    Returns:
        Floor data dict with added keys: is_base=True, selection_method="auto".

    Raises:
        FloorSelectionError: If no suitable single-polygon floor can be found.
    """
    if not floor_data:
        raise FloorSelectionError(
            "No floor data provided. Run floor extraction first."
        )

    areas = [f["area"] for f in floor_data]
    mean_area = float(np.mean(areas))

    candidates = [
        f for f in floor_data
        if not hasattr(f["polygon"], "geoms")
        and mean_area > 0
        and abs(f["area"] - mean_area) / mean_area < 0.20
    ]

    if not candidates:
        raise FloorSelectionError(
            "No suitable base floor found. The mesh may not be watertight or floor sections "
            "are not uniform. Please check the mesh and regenerate, or manually select a floor."
        )

    cx_avg = float(np.mean([c["centroid"][0] for c in candidates]))
    cy_avg = float(np.mean([c["centroid"][1] for c in candidates]))

    best = min(
        candidates,
        key=lambda f: (f["centroid"][0] - cx_avg) ** 2 + (f["centroid"][1] - cy_avg) ** 2,
    )

    result = dict(best)
    result["is_base"] = True
    result["selection_method"] = "auto"
    return result


def detect_floor_heights(mesh, typical_floor_height: float = None) -> list:
    """Detect floor slab heights from vertex Z-distribution.

    Peaks in Z-density correspond to floor slabs (many coplanar vertices).
    Returns slice heights offset above each slab.

    Args:
        mesh: Normalized trimesh (Z-up, ground at Z=0).
        typical_floor_height: Expected floor-to-floor height for peak spacing.

    Returns:
        Sorted list of slice heights (floats).
    """
    if typical_floor_height is None:
        typical_floor_height = config.DEFAULT_FLOOR_HEIGHT

    z_coords = mesh.vertices[:, 2]
    hist, bin_edges = np.histogram(z_coords, bins=100)
    bin_centers = (bin_edges[:-1] + bin_edges[1:]) / 2

    # distance param: peaks must be separated by at least half a floor height in bins
    bin_width = bin_centers[1] - bin_centers[0]
    min_distance = max(1, int((typical_floor_height * 0.5) / bin_width))

    peaks, _ = find_peaks(hist, height=np.mean(hist), distance=min_distance)
    floor_z = sorted(bin_centers[peaks].tolist())

    # --- Post-process slab positions ---
    # 1. Snap the lowest slab to Z=0 if it's within 0.8 m of ground.
    #    Meshes often have vertices slightly above the true ground slab.
    if floor_z and floor_z[0] < 0.8:
        floor_z[0] = 0.0

    # 2. Enforce minimum 2.5 m between consecutive slabs.
    #    Removes false peaks (window ledges, decorative bands, etc.).
    regularized = [floor_z[0]] if floor_z else []
    for z in floor_z[1:]:
        if z - regularized[-1] >= 2.5:
            regularized.append(z)
    floor_z = np.array(regularized)

    # Offset above slab to cut just above the floor surface
    slice_heights = floor_z + config.DEFAULT_SLICE_OFFSET

    # Filter out heights too close to top/bottom
    z_max = mesh.bounds[1][2]
    slice_heights = slice_heights[
        (slice_heights > 0.1) & (slice_heights < z_max - 0.1)
    ]

    result = sorted(slice_heights.tolist())
    logger.info("Detected %d floor heights: %s", len(result), [f"{h:.2f}" for h in result])
    return result


def extract_floor_polygon(mesh, height: float, simplify_tolerance: float = None) -> dict | None:
    """Extract a clean 2D floor polygon at given height.

    Args:
        mesh: Normalized trimesh.
        height: Z-height to slice at.
        simplify_tolerance: Shapely simplification tolerance.

    Returns:
        Dict with keys: height, polygon, area, centroid, bbox, section_3d.
        None if no intersection found.
    """
    if simplify_tolerance is None:
        simplify_tolerance = config.SIMPLIFY_TOLERANCE

    logger.debug("Slicing at z=%.2f", height)
    section = mesh.section(plane_origin=[0, 0, height], plane_normal=[0, 0, 1])
    if section is None:
        logger.warning("No intersection at z=%.2f", height)
        return None

    slice_2d, _ = section.to_planar()
    polygons = slice_2d.polygons_full
    if not polygons:
        return None

    combined = unary_union(polygons)
    clean = make_valid(combined.simplify(simplify_tolerance, preserve_topology=True))

    result = {
        "height": height,
        "polygon": clean,
        "area": float(clean.area),
        "centroid": clean.centroid.coords[0],
        "bbox": clean.bounds,
        "section_3d": section,
    }
    logger.debug("z=%.2f: area=%.2f m2, centroid=(%.2f, %.2f)",
                 height, result["area"], result["centroid"][0], result["centroid"][1])
    return result


def slice_all_floors(mesh, heights: list = None) -> list:
    """Extract floor polygons at given or auto-detected heights.

    Args:
        mesh: Normalized trimesh.
        heights: Explicit slice heights. If None, auto-detect.

    Returns:
        List of floor data dicts (from extract_floor_polygon).
    """
    if heights is None:
        heights = detect_floor_heights(mesh)

    results = []
    for h in heights:
        data = extract_floor_polygon(mesh, h)
        if data is not None:
            results.append(data)

    return results
