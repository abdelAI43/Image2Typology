"""Export a solved layout to a Rhino .3dm file (rhino3dm 8.x).

One Brep box per room, on a Rhino layer named after the room and coloured by its
function. Returns the .3dm as bytes. This is the thesis's Rhino-ready CAD output
(V3 milestone M5); the room metadata comes from the typology graph, never hardcoded.
"""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

# 3dm file format version to write (Rhino 7 archive — broadly compatible).
_3DM_VERSION = 7


def rooms_to_3dm_bytes(rooms_m: dict, meta: dict, floor_height: float = 2.7) -> bytes:
    """Build a .3dm: a closed-box Brep per room, layer-named + coloured by function.

    Args:
        rooms_m: {room_id: (x0, y0, w, l)} in metres (solver output).
        meta:    {room_id: {display_label, label, color, ...}} (node_meta_from_entry).
        floor_height: extrusion height in metres.

    Returns:
        Raw bytes of the .3dm archive.
    """
    import rhino3dm as r

    model = r.File3dm()
    try:
        model.ApplicationName = "From Image to Typology"
    except Exception:
        pass

    layer_idx: dict[str, int] = {}

    def _layer_for(rid: str) -> int:
        if rid in layer_idx:
            return layer_idx[rid]
        m = meta.get(rid, {})
        lay = r.Layer()
        lay.Name = str(m.get("display_label") or m.get("label") or rid)
        hexc = str(m.get("color") or "#CCCCCC").lstrip("#")
        try:
            cr, cg, cb = int(hexc[0:2], 16), int(hexc[2:4], 16), int(hexc[4:6], 16)
        except (ValueError, IndexError):
            cr, cg, cb = 204, 204, 204
        lay.Color = (cr, cg, cb, 255)
        idx = model.Layers.Add(lay)
        layer_idx[rid] = idx
        return idx

    for rid, rect in rooms_m.items():
        x0, y0, w, l = rect
        if w <= 1e-6 or l <= 1e-6:
            continue
        bbox = r.BoundingBox(
            r.Point3d(float(x0), float(y0), 0.0),
            r.Point3d(float(x0 + w), float(y0 + l), float(floor_height)),
        )
        brep = r.Brep.CreateFromBoundingBox(bbox)
        if brep is None:
            continue
        attr = r.ObjectAttributes()
        attr.LayerIndex = _layer_for(rid)
        attr.Name = str(rid)
        model.Objects.AddBrep(brep, attr)

    # Write to a temp file then read bytes (Write is the most version-stable path).
    with tempfile.NamedTemporaryFile(suffix=".3dm", delete=False) as tf:
        tmp = tf.name
    try:
        model.Write(tmp, _3DM_VERSION)
        return Path(tmp).read_bytes()
    finally:
        try:
            os.unlink(tmp)
        except OSError:
            pass
