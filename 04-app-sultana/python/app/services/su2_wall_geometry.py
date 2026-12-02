"""Read-only distances to the actual exterior CAD air-domain boundary.

Original CAD SI and body coordinates are deliberately separate. These sampled
distances neither repair the mesh nor prove a global Hausdorff/error bound.
"""
from hashlib import sha256
import json
import math
from pathlib import Path

import numpy as np


def _points(values):
    points = np.asarray(values, dtype=float)
    if points.ndim != 2 or points.shape[1] != 3 or not len(points) or not np.isfinite(points).all():
        raise ValueError('Se requieren puntos CAD SI finitos con forma N por 3')
    return points


def body_to_cad_points(points_body_m, *, z_mid_m):
    points = _points(points_body_m)
    if not math.isfinite(z_mid_m):
        raise ValueError('Origen longitudinal CAD no finito')
    return np.column_stack((-points[:, 2], points[:, 1], points[:, 0]+z_mid_m))


def _distance_to_faces(point, faces, boxes):
    """Exact OCC distance to trimmed faces; AABBs only prune candidates."""
    import gmsh
    bounds = np.asarray([boxes[face] for face in faces])
    gaps = np.maximum(np.maximum(bounds[:, :3]-point, point-bounds[:, 3:]), 0.)
    lower = np.linalg.norm(gaps, axis=1)
    best, owner, closest = math.inf, None, None
    query = gmsh.model.occ.addPoint(*point.tolist())
    try:
        for i in np.argsort(lower):
            if lower[i] > best+1e-12:
                break
            face = faces[int(i)]
            result = gmsh.model.occ.getDistance(0, query, 2, face)
            distance = float(result[0])
            if not math.isfinite(distance) or distance < 0:
                raise ValueError(f'Distancia OCC no disponible para cara exterior {face}')
            if distance < best:
                best, owner, closest = distance, face, [float(v) for v in result[4:7]]
    finally:
        gmsh.model.occ.remove([(0, query)], recursive=False)
    if owner is None:
        raise ValueError('No se identificó pared CAD exterior')
    return best, owner, closest


def compare_wall_geometry(step_path: Path, frontier_path: Path, query_points_cad_m: np.ndarray) -> dict:
    queries = _points(query_points_cad_m)
    step_path, frontier_path = Path(step_path), Path(frontier_path)
    source_hash = sha256(step_path.read_bytes()).hexdigest()
    with np.load(frontier_path, allow_pickle=False) as archive:
        points, triangles, face_ids, marker_ids, names = (
            archive[name].copy() for name in ('points_m','triangles','face_ids','marker_ids','marker_names'))
    _points(points)
    if (triangles.ndim != 2 or triangles.shape[1] != 3 or not len(triangles)
            or not np.issubdtype(triangles.dtype, np.integer)
            or triangles.min() < 0 or triangles.max() >= len(points)
            or face_ids.shape != (len(triangles),) or marker_ids.shape != (len(triangles),)
            or not np.issubdtype(face_ids.dtype, np.integer)
            or not np.issubdtype(marker_ids.dtype, np.integer)
            or names.ndim != 1 or marker_ids.min() < 0 or marker_ids.max() >= len(names)):
        raise ValueError('Frontera CAD con conectividad, caras o marcadores inválidos')
    wall = np.asarray([str(names[i]) != 'farfield' for i in marker_ids])
    if not wall.any():
        raise ValueError('La frontera no contiene pared')
    triangles, face_ids, marker_ids = triangles[wall], face_ids[wall], marker_ids[wall]
    import pyvista as pv
    mesh = pv.PolyData(points, np.column_stack((np.full(len(triangles),3),triangles)).ravel())
    cells, closest_mesh = mesh.find_closest_cell(queries, return_closest_point=True)
    cells = np.atleast_1d(cells)
    import gmsh
    if gmsh.isInitialized():
        raise RuntimeError('La comparación debe poseer su propia sesión Gmsh')
    from app.services.su2_step import (step_hinge_metadata, load_step_geometry,
        external_air_volume, _wall_groups, _is_farfield_face, diagnostic_domain_padding)
    audit_path = frontier_path.parent/'laboratory.json'
    audit = json.loads(audit_path.read_text(encoding='utf-8')) if audit_path.is_file() else {}
    report = dict(schema='sultana.exterior-wall-geometry', version=1,
        source_sha256=source_hash, frontier_sha256=sha256(frontier_path.read_bytes()).hexdigest(),
        coordinate_frame='original CAD SI; body queries require explicit inverse transform',
        global_hausdorff_bound_proven=False, physical_validation=False,
        scope='query-point distance comparison only; not a topology or CFD acceptance gate')
    gmsh.initialize()
    try:
        gmsh.option.setNumber('General.Terminal', 0)
        gmsh.option.setString('Geometry.OCCTargetUnit', 'M')
        gmsh.model.add('Exterior wall distance, no source edits')
        sealed = step_hinge_metadata(step_path)
        if sealed:
            geom = load_step_geometry(step_path, tuple(audit.get('canard_deg',(0.,)*4)))
            solids = geom['solids']
        else:
            gmsh.model.occ.importShapes(str(step_path))
            gmsh.model.occ.synchronize()
            solids = gmsh.model.getEntities(3)
            if not solids:
                raise ValueError('El CAD no contiene sólidos cerrados')
            geom = None
        boxes = np.asarray([gmsh.model.getBoundingBox(d,t) for d,t in solids])
        bb = np.r_[boxes[:,:3].min(axis=0),boxes[:,3:].max(axis=0)]
        length = geom['body_length_m'] if geom else float(np.max(bb[3:]-bb[:3]))
        padding = diagnostic_domain_padding(length,audit)
        lo, hi = bb[:3]-padding, bb[3:]+padding
        bounds = tuple(np.r_[lo,hi])
        outer = gmsh.model.occ.addBox(*lo.tolist(),*(hi-lo).tolist())
        volumes,_ = gmsh.model.occ.cut([(3,outer)],solids,removeTool=False)
        gmsh.model.occ.synchronize()
        fluid = external_air_volume(volumes,bounds)
        isolated = [t for d,t in volumes if d==3 and t!=fluid]
        if geom:
            groups = _wall_groups(fluid,geom,bounds)
            groups.pop('farfield')
        else:
            groups = {'rocket':[face for _,face in gmsh.model.getBoundary([(3,fluid)],oriented=False)
                                if not _is_farfield_face(face,bounds)]}
        exterior = sorted({face for faces in groups.values() for face in faces})
        if not exterior:
            raise ValueError('No existe pared expuesta al dominio exterior')
        solid_labels = {t:'rocket' for _,t in solids}
        if geom:
            solid_labels.update({tag:f'canard_{i+1}' for i,tag in enumerate(geom['canard_tags'])})
        face_boxes = {face:np.array(gmsh.model.getBoundingBox(2,face)) for face in exterior}
        unmapped = sorted({int(f) for f in face_ids if int(f) not in exterior})
        mismatches = sorted({(int(f),str(names[m])) for f,m in zip(face_ids,marker_ids)
                             if int(f) not in groups.get(str(names[m]),[])})
        report.update(exterior_face_ids=exterior,
            exterior_face_ids_by_marker={k:sorted(v) for k,v in groups.items()},
            isolated_air_volumes_excluded=len(isolated),
            unmapped_frontier_face_ids=unmapped,
            marker_face_mismatches=[list(v) for v in mismatches],queries=[])
        for point, cell, mesh_point in zip(queries,cells,np.asarray(closest_mesh).reshape(-1,3)):
            face = int(face_ids[cell]); marker = str(names[marker_ids[cell]])
            distance, nearest, cad_point = _distance_to_faces(point,exterior,face_boxes)
            same = _distance_to_faces(point,[face],face_boxes)[0] if face in exterior else None
            report['queries'].append(dict(point_cad_m=point.tolist(),
                inside_external_air=bool(gmsh.model.isInside(3,fluid,point.tolist())),
                inside_original_solids=sorted({solid_labels[t] for d,t in solids
                    if gmsh.model.isInside(d,t,point.tolist())}),
                classification_note='OCC closed-set membership; boundary points require distance/tolerance interpretation',
                distance_to_mesh_wall_m=float(np.linalg.norm(point-mesh_point)),
                closest_mesh_point_cad_m=mesh_point.tolist(),nearest_mesh_face_id=face,
                nearest_mesh_marker=marker,
                distance_to_same_cad_face_m=same,
                distance_to_nearest_exterior_cad_m=distance,
                nearest_exterior_cad_face=nearest,closest_exterior_cad_point_m=cad_point))
        report['comparison_complete'] = not unmapped and not mismatches
    finally:
        gmsh.finalize()
    if sha256(step_path.read_bytes()).hexdigest() != source_hash:
        raise ValueError('El STEP cambió durante la comparación; evidencia inválida')
    return report
