"""Mesh format normalisation — convert any mesh file to self-contained GLB bytes.

The 3D viewer (react-three-fiber / GLTFLoader) and the Floor Editor only render
glTF/GLB. Hunyuan returns OBJ (inside a ZIP), and users may upload OBJ/STL/FBX/PLY.
This module loads whatever the file is via trimesh and re-exports it as embedded
GLB bytes, so everything stored as a ``mesh`` / ``model3d`` artifact is guaranteed
loadable by the viewer regardless of what the generator/user provided.
"""

from __future__ import annotations

from pathlib import Path


def to_glb_bytes(path: str | Path) -> bytes:
    """Load a mesh file (any trimesh-supported format) and return embedded GLB bytes.

    Raises whatever trimesh raises if the file can't be parsed — callers decide how
    to surface that (e.g. HTTP 422 / 502).
    """
    import trimesh

    obj = trimesh.load(str(path), force="scene")
    data = obj.export(file_type="glb")
    return data if isinstance(data, (bytes, bytearray)) else bytes(data)
