"""Auditable neutral CAD tessellation for viewing, not a CFD result or mesh."""
from hashlib import sha256
import json
from pathlib import Path

import numpy as np


def export_step_preview(source: Path, target: Path) -> dict:
    import gmsh
    import pyvista as pv
    from app.services.su2_step import load_step_geometry
    gmsh.initialize()
    try:
        gmsh.option.setNumber("General.Terminal", 0)
        gmsh.option.setNumber("General.NumThreads", 2)
        geom = load_step_geometry(source, (0, 0, 0, 0))
        gmsh.option.setNumber("Mesh.MeshSizeMax", .01)
        gmsh.option.setNumber("Mesh.MeshSizeFromCurvature", 0)
        gmsh.option.setNumber("Mesh.MinimumCirclePoints", 24)
        gmsh.model.mesh.generate(2)
        gmsh.model.mesh.affineTransform([0, 0, 1, -geom["longitudinal_origin_step_m"],
                                        0, 1, 0, 0, -1, 0, 0, 0, 0, 0, 0, 1])
        tags, coordinates, _ = gmsh.model.mesh.getNodes()
        indices = {int(tag): i for i, tag in enumerate(tags)}
        triangles, labels = [], []
        for _, tag in geom["solids"]:
            group = geom["canard_tags"].index(tag)+1 if tag in geom["canard_tags"] else 0
            for _, face in gmsh.model.getBoundary([(3, tag)], oriented=False):
                types, _, node_lists = gmsh.model.mesh.getElements(2, face)
                for typ, ns in zip(types, node_lists):
                    if typ != 2:
                        raise ValueError("Vista CAD: se requieren triángulos lineales")
                    ts = np.asarray(ns).reshape(-1, 3)
                    triangles.extend([[indices[int(n)] for n in t] for t in ts])
                    labels.extend([group]*len(ts))
        surface = pv.PolyData(np.asarray(coordinates).reshape(-1, 3),
                              np.column_stack((np.full(len(triangles), 3), triangles)).ravel())
        surface.cell_data["cad_part"] = np.array(labels, dtype=np.int32)
        target.parent.mkdir(parents=True, exist_ok=True)
        surface.clean().save(target)
        meta = {k: v for k, v in geom.items() if k not in ("solids", "canard_tags")}
        meta.update(source_sha256=sha256(source.read_bytes()).hexdigest(),
                    preview_sha256=sha256(target.read_bytes()).hexdigest(),
                    kind="neutral CAD tessellation; not a CFD result", format="SI/+X")
        target.with_suffix(".json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
        return meta
    finally:
        gmsh.finalize()
