"""Build an exterior tetrahedral SU2 mesh from a baked, closed STL."""
from __future__ import annotations

import json
from pathlib import Path
import sys


def exterior_envelope(mesh):
    """Union watertight parts without changing their external CAD envelope."""
    import manifold3d
    import numpy as np
    import pyvista as pv
    from hashlib import sha256
    parts = mesh.split_bodies()
    solids = []
    for part in parts:
        surface = part.extract_surface(algorithm="dataset_surface").clean().triangulate()
        surface = surface.compute_normals(auto_orient_normals=True, consistent_normals=True, split_vertices=False)
        faces = surface.faces.reshape(-1, 4)[:, 1:]
        solid = manifold3d.Manifold(manifold3d.Mesh64(
            np.ascontiguousarray(surface.points, dtype=np.float64),
            np.ascontiguousarray(faces, dtype=np.uint64)))
        if solid.is_empty() or solid.status() != manifold3d.Error.NoError:
            raise ValueError(f"Componente no orientable/manifold: {solid.status()}")
        solids.append(solid)
    merged = manifold3d.Manifold.batch_boolean(solids, manifold3d.OpType.Add)
    if merged.is_empty() or merged.status() != manifold3d.Error.NoError:
        raise ValueError(f"Unión exterior falló: {merged.status()}")
    # Remove CAD/boolean slivers that tetrahedralizers classify as coincident.
    # Manifold bounds every surface displacement by this tolerance (10 um).
    merged = merged.as_original().simplify(1e-5)
    output = merged.to_mesh64()
    points = np.array(output.vert_properties, dtype=np.float64)[:, :3].copy()
    triangles = np.array(output.tri_verts, dtype=np.int64)
    faces = np.column_stack((np.full(len(triangles), 3), triangles)).ravel()
    envelope = pv.PolyData(points, faces).clean().triangulate()
    if envelope.n_open_edges:
        raise ValueError("La unión exterior tiene bordes abiertos")
    return envelope, {"input_shells": len(parts), "output_shells": len(envelope.split_bodies()),
                      "method": "manifold boolean union + bounded sliver cleanup",
                      "surface_tolerance_m": 1e-5, "faces": envelope.n_cells,
                      "sha256": sha256(envelope.points.tobytes() + envelope.faces.tobytes()).hexdigest()}




def refine_surface(mesh, edge_size: float):
    """Conforming linear edge subdivision; shared edges share midpoint IDs."""
    import numpy as np
    import pyvista as pv
    points = mesh.points.astype(np.float64).tolist()
    triangles = mesh.faces.reshape(-1, 4)[:, 1:].tolist()
    for _ in range(16):
        coordinates = np.asarray(points)
        edges = np.unique(np.sort(np.vstack((np.asarray(triangles)[:, [0, 1]],
            np.asarray(triangles)[:, [1, 2]], np.asarray(triangles)[:, [2, 0]])), axis=1), axis=0)
        long = edges[np.linalg.norm(coordinates[edges[:, 0]]-coordinates[edges[:, 1]], axis=1) > edge_size * (1+1e-10)]
        if not len(long):
            faces = np.column_stack((np.full(len(triangles), 3), triangles)).ravel()
            result = pv.PolyData(np.asarray(points), faces)
            if result.n_open_edges:
                raise ValueError("Refinamiento superficial no conformante")
            return result
        midpoint = {}
        for a, b in long:
            midpoint[(int(a), int(b))] = len(points)
            points.append(((coordinates[a]+coordinates[b])/2).tolist())
        refined = []
        for a, b, c in triangles:
            vertices = [a, b, c]
            mids = [midpoint.get(tuple(sorted(pair))) for pair in ((a, b), (b, c), (c, a))]
            count = sum(v is not None for v in mids)
            if count == 0:
                refined.append((a, b, c)); continue
            if count == 3:
                ab, bc, ca = mids
                refined.extend(((a, ab, ca), (ab, b, bc), (ca, bc, c), (ab, bc, ca))); continue
            # Rotate to a canonical split pattern while preserving orientation.
            k = mids.index(None) if count == 2 else next(i for i, v in enumerate(mids) if v is not None)
            shift = (k+1)%3 if count == 2 else k
            a, b, c = vertices[shift:] + vertices[:shift]
            ab, bc, ca = mids[shift:] + mids[:shift]
            if count == 1:
                refined.extend(((a, ab, c), (ab, b, c)))
            else:
                refined.extend(((a, ab, c), (ab, bc, c), (ab, b, bc)))
        triangles = refined
        if len(triangles) > 250_000:
            raise ValueError("Superficie excesiva para perfil portátil; aumenta el tamaño de malla")
    raise ValueError("No se alcanzó el tamaño superficial solicitado")


def validate_tetra_quality(quality) -> float:
    import numpy as np
    # Reject numerical slivers even when their signed volume is barely positive.
    if not len(quality) or not np.isfinite(quality).all() or min(quality) < 1e-6:
        raise ValueError("Malla con calidad minSICN inferior a 1e-6; corrige superficies/triángulos casi coincidentes del CAD")
    return float(min(quality))


def build_mesh(case: Path) -> dict:
    """Tetrahedralize the faceted PLC directly; Gmsh only exports SU2 format.

    TetGen avoids CAD surface reparametrization and excludes each closed solid
    using a verified interior point. Original input facets retain wall markers.
    """
    import gmsh
    import numpy as np
    import pyvista as pv
    import tetgen

    audit = json.loads((case / "laboratory.json").read_text(encoding="utf-8"))
    if audit.get("geometry", {}).get("format") == "step":
        from app.services.su2_step import build_step_mesh
        return build_step_mesh(case, audit)
    mesh = pv.read(case / "geometry/rocket.stl").clean().triangulate()
    if mesh.n_open_edges or mesh.n_points < 4 or not np.isfinite(mesh.points).all():
        raise ValueError("STL abierto, vacío o no finito; exporta sólidos cerrados en metros/+X")
    if max(mesh.bounds[1]-mesh.bounds[0], mesh.bounds[3]-mesh.bounds[2], mesh.bounds[5]-mesh.bounds[4]) > 20:
        raise ValueError("STL fuera de escala: se requieren metros, no milímetros")
    mesh, envelope_audit = exterior_envelope(mesh)
    mesh = refine_surface(mesh, float(audit["mesh_size_m"]))
    mesh.save(case / "geometry/exterior.stl")
    shells = mesh.split_bodies()
    padding = max((mesh.bounds[1] - mesh.bounds[0]) * 3, .5)
    bounds = tuple(v + (-padding if i % 2 == 0 else padding) for i, v in enumerate(mesh.bounds))
    box = refine_surface(pv.Box(bounds=bounds).triangulate(), float(audit["farfield_size_m"]))
    faces = mesh.faces.reshape(-1, 4)[:, 1:]
    outer_faces = box.faces.reshape(-1, 4)[:, 1:] + mesh.n_points
    points = np.vstack((mesh.points, box.points)).astype(np.float64)
    markers = np.concatenate((np.ones(len(faces), dtype=np.int32),
                              np.full(len(outer_faces), 2, dtype=np.int32)))
    tetra = tetgen.TetGen(points, np.vstack((faces, outer_faces)).astype(np.int32), markers)
    holes = []
    for part in shells:
        surface = part.extract_surface(algorithm="dataset_surface").clean().triangulate()
        normals = surface.compute_normals(auto_orient_normals=True, consistent_normals=True,
                                          split_vertices=False).cell_data["Normals"]
        # A concave shell's bounding-box center need not be inside it.
        centers = surface.cell_centers().points
        indices = np.linspace(0, len(centers)-1, min(128, len(centers)), dtype=int)
        offset = normals[indices] * max(surface.length * 1e-5, 1e-7)
        candidates = np.vstack(([surface.center], centers[indices]-offset, centers[indices]+offset))
        inside = pv.PolyData(candidates).select_enclosed_points(surface, tolerance=1e-7)
        selected = np.flatnonzero(inside.point_data["SelectedPoints"])
        if not len(selected):
            raise ValueError("No se pudo verificar un punto interior para excluir un sólido del flujo")
        hole = candidates[selected[0]]
        holes.append(hole.tolist())
        tetra.add_hole(hole)
    print(f"CFD_MESH tetrahedralizing {mesh.n_cells} wall facets; {len(holes)} solid holes", flush=True)
    precision = dict(epsilon=1e-10, collinear_ang_tol=179.99999,
                     facet_separate_ang_tol=179.99999, nomergefacet=True)
    nodes, cells, _, _ = tetra.tetrahedralize(order=1, quality=True, minratio=3,
        nobisect=True, opt_iterations=1, steinerleft=100_000, quiet=True, **precision)
    if not len(cells) or len(cells) > 1_000_000:
        raise ValueError(f"Malla vacía o demasiado grande para perfil portátil ({len(cells)} celdas)")
    boundary = tetra.trifaces
    boundary_markers = tetra.triface_markers
    if not all(np.any(boundary_markers == m) for m in (1, 2)):
        raise ValueError("TetGen perdió los marcadores de pared/campo lejano")
    preview = tetra.grid
    preview.save(case / "mesh_preview.vtu")
    gmsh.initialize()
    try:
        gmsh.model.add("Sultana")
        gmsh.model.addDiscreteEntity(3, 1)
        gmsh.model.mesh.addNodes(3, 1, np.arange(1, len(nodes)+1).tolist(), nodes.ravel().tolist())
        gmsh.model.mesh.addElementsByType(1, 4, np.arange(1, len(cells)+1).tolist(), (cells+1).ravel().tolist())
        quality = gmsh.model.mesh.getElementQualities(list(range(1, len(cells)+1)), "minSICN")
        minimum_quality = validate_tetra_quality(quality)
        offset = len(cells)+1
        for marker, name in ((1, "rocket"), (2, "farfield")):
            triangles = boundary[boundary_markers == marker]
            gmsh.model.addDiscreteEntity(2, marker)
            gmsh.model.mesh.addElementsByType(marker, 2, list(range(offset, offset+len(triangles))),
                                             (triangles+1).ravel().tolist())
            gmsh.model.addPhysicalGroup(2, [marker], name=name)
            offset += len(triangles)
        gmsh.model.addPhysicalGroup(3, [1], name="fluid")
        gmsh.write(str(case / "mesh.su2"))
        result = {"valid": True, "cells": len(cells), "min_sicn": minimum_quality,
                  "quality_floor": 1e-6,
                  "mesher": "TetGen PLC / Gmsh SU2 export", "wall_markers": ["rocket"],
                  "closed_shells": len(shells), "solid_holes_m": holes, "envelope": envelope_audit,
                  "boundary_layers": False,
                  "note": "Exploratory tetrahedral mesh; perform wall resolution/refinement study."}
        (case / "mesh_audit.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
        return result
    finally:
        gmsh.finalize()


def main(argv=None) -> int:
    import argparse
    parser = argparse.ArgumentParser(description='Supervised SU2 meshing worker')
    parser.add_argument('case', type=Path)
    case = parser.parse_args(argv).case.resolve()
    try:
        result = build_mesh(case)
        print("CFD_MESH_OK " + json.dumps(result), flush=True)
        return 0
    except Exception as exc:
        (case / "mesh_audit.json").write_text(json.dumps({"valid": False, "detail": str(exc)}))
        print("CFD_MESH_ERROR " + str(exc), flush=True)
        return 21


if __name__ == "__main__":
    raise SystemExit(main())
