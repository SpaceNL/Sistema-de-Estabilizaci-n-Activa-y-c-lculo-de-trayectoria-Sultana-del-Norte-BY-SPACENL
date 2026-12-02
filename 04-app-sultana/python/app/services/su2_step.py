"""Mesh the supplied STEP B-rep, without a faceted or simplified substitute.

Called in the supervised mesher child, never on the GUI thread. Gmsh owns the
OpenCASCADE session. Original input remains unchanged. Explicitly prepared,
sealed CFD copies carry hash-bound physical hinge metadata alongside the STEP.
"""
from __future__ import annotations

from hashlib import sha256
import json
import math
from pathlib import Path

import numpy as np


WALLS = ("rocket", "canard_1", "canard_2", "canard_3", "canard_4")


def diagnostic_domain_padding(body_length_m: float, audit: dict) -> float:
    """Explicit laboratory-only domain control; the product default is unchanged."""
    lengths=float(audit.get('mesh_diagnostics',{}).get('domain_padding_lengths',3.))
    if not math.isfinite(lengths) or not 1<=lengths<=10:
        raise ValueError('STEP: separación del dominio diagnóstico inválida')
    return max(lengths*body_length_m,.5)


def configure_reproducible_mesher() -> dict:
    """Mesh resources are independent of the requested SU2 MPI processes."""
    import gmsh
    gmsh.option.setNumber('General.NumThreads', 1)
    for dimension in (1, 2, 3): gmsh.option.setNumber(f'Mesh.MaxNumThreads{dimension}D', 1)
    gmsh.option.setNumber('Mesh.RandomSeed', 1)
    gmsh.option.setNumber('Mesh.RandomFactor', 1e-9)
    gmsh.option.setNumber('Mesh.Algorithm', 6)
    return dict(threads=1, random_seed=1, random_factor=1e-9, algorithm_2d=6,
                gmsh_version=gmsh.__version__, numpy_version=np.__version__)


def mesh_fingerprint(points, tetrahedra, triangles, markers) -> str:
    """Exact coordinates/connectivity/marker hash, independent of node numbering.

    No rounding, welding or node motion; this is evidence, never a mesh repair.
    """
    points = np.asarray(points, dtype=np.float64) + 0.
    order = np.lexsort(points.T[::-1]); rank = np.empty(len(points), dtype=np.int64)
    rank[order] = np.arange(len(points))
    def ordered_rows(rows):
        return rows[np.lexsort(rows.T[::-1])] if len(rows) else rows
    cells = ordered_rows(np.sort(rank[np.asarray(tetrahedra, dtype=np.int64)], axis=1))
    boundary = ordered_rows(np.column_stack((np.sort(rank[np.asarray(triangles, dtype=np.int64)], axis=1), markers)))
    digest = sha256()
    for values, dtype in ((points[order], '<f8'), (cells, '<i8'), (boundary, '<i8')):
        digest.update(str(values.shape).encode('ascii')); digest.update(values.astype(dtype).tobytes())
    return digest.hexdigest()


def surface_remesh_faces(frontier: dict, available_faces: set[int]) -> tuple[int, ...]:
    """Only an isolated, completely audited open-edge defect gets one retry."""
    if (frontier.get('valid') or not frontier.get('open_edges') or frontier.get('intersection_pairs')
            or frontier.get('degenerate_triangles') or frontier.get('nonmanifold_edges') or frontier.get('nonmanifold_vertices')
            or frontier.get('intersection_scan_complete') is not True): return ()
    faces = tuple(sorted({int(f) for row in frontier.get('open_edge_face_ids', []) for f in row}))
    if not set(faces) <= available_faces: raise ValueError('STEP: arista asignada a una cara inexistente')
    return faces


def cad_topology_evidence(faces: list[int]) -> dict:
    """Check exact CAD curve incidence, including repeated periodic seams.

    Zero-length pole curves are retained as diagnostics, not treated as holes.
    This does not heal CAD or prove absence of geometric self-intersections.
    """
    import gmsh
    owners = {}
    for face in faces:
        _, loops = gmsh.model.occ.getCurveLoops(face)
        for loop in loops:
            for curve in loop: owners.setdefault(abs(int(curve)), []).append(int(face))
    curves = [dict(curve=curve, faces=values, incidences=len(values),
                   length_m=float(gmsh.model.occ.getMass(1,curve))) for curve,values in sorted(owners.items())]
    defects = [item for item in curves if item['incidences'] != 2 and item['length_m'] > 1e-12]
    return dict(closed_curve_incidence=bool(faces) and not defects, curves=curves,
                defective_curves=defects, method='OCC exact loops; no sewing, node welding or healing')


def add_local_refinement_fields(base: int, regions: list[dict], z_mid: float,
                                base_size: float, farfield_size: float) -> tuple[int,list[int]]:
    """Explicit diagnostic refinement only; CAD-constrained meshing remains intact."""
    import gmsh
    balls=[]
    for region in regions:
        center=np.asarray(region['center_body_m'],dtype=float)
        radius=float(region['radius_m']); size=float(region['size_m'])
        if (center.shape != (3,) or not np.isfinite(center).all()
                or not math.isfinite(radius) or radius <= 0
                or not math.isfinite(size) or not 0 < size <= base_size):
            raise ValueError('STEP: región de refinamiento diagnóstico inválida')
        ball=gmsh.model.mesh.field.add('Ball'); balls.append(ball)
        native=(-float(center[2]),float(center[1]),float(center[0])+z_mid)
        options=dict(zip(('XCenter','YCenter','ZCenter'),native))
        options.update(Radius=radius,Thickness=radius/2,VIn=size,VOut=farfield_size)
        for name,value in options.items(): gmsh.model.mesh.field.setNumber(ball,name,value)
    if not balls: return base,[]
    combined=gmsh.model.mesh.field.add('Min')
    gmsh.model.mesh.field.setNumbers(combined,'FieldsList',[base,*balls])
    return combined,balls


def verify_volume_frontier(tetrahedra, triangles) -> dict:
    """Every external tetra face must be exactly one tagged surface triangle."""
    tetrahedra=np.asarray(tetrahedra,dtype=np.int64).reshape(-1,4)
    triangles=np.sort(np.asarray(triangles,dtype=np.int64).reshape(-1,3),axis=1)
    faces=np.sort(tetrahedra[:,[[0,1,2],[0,1,3],[0,2,3],[1,2,3]]].reshape(-1,3),axis=1)
    unique,counts=np.unique(faces,axis=0,return_counts=True)
    external=set(map(tuple,unique[counts==1])); marked=set(map(tuple,triangles))
    from app.services.su2_surface_audit import vertex_link_defects
    report=dict(external_faces=len(external), tagged_faces=len(marked),
                duplicate_boundary_triangles=len(triangles)-len(marked),
                duplicate_tetrahedra=len(tetrahedra)-len(np.unique(np.sort(tetrahedra,axis=1),axis=0)),
                nonmanifold_tetra_faces=int(np.count_nonzero(counts>2)),
                nonmanifold_boundary_vertices=len(vertex_link_defects(unique[counts==1])),
                missing_boundary_faces=len(external-marked), extra_boundary_faces=len(marked-external))
    report['valid']=bool(len(tetrahedra)) and not any(report[key] for key in (
        'duplicate_boundary_triangles','duplicate_tetrahedra','nonmanifold_tetra_faces','nonmanifold_boundary_vertices',
        'missing_boundary_faces','extra_boundary_faces'))
    return report


def _frontier_fingerprint(points, triangles, faces, markers):
    used,inverse=np.unique(triangles,return_inverse=True)
    return mesh_fingerprint(np.asarray(points)[used],np.empty((0,4),dtype=np.int64),
                            inverse.reshape(-1,3),np.column_stack((faces,markers)))


def step_hinge_metadata(source: Path) -> dict | None:
    path = source.with_suffix(".hinges.json")
    if not path.exists():
        return None
    metadata = json.loads(path.read_text(encoding="utf-8"))
    if metadata.get("step_sha256") != sha256(source.read_bytes()).hexdigest():
        raise ValueError("STEP: SHA256 no coincide con los ejes de articulación guardados")
    if metadata.get("schema") != "sultana.sealed-step-hinges.v1" or metadata.get("apertures_sealed") is not True:
        raise ValueError("STEP: metadatos de cierre/articulación no reconocidos")
    hinges = metadata.get("hinges_native_m", [])
    if len(hinges) != 4:
        raise ValueError("STEP: faltan los cuatro ejes físicos guardados")
    for k, hinge in enumerate(hinges, 1):
        pivot, axis = np.asarray(hinge["pivot_m"], dtype=float), np.asarray(hinge["axis"], dtype=float)
        if (hinge.get("canard") != k or pivot.shape != (3,) or axis.shape != (3,)
                or not np.isfinite(pivot).all() or not np.isfinite(axis).all()
                or not math.isclose(float(np.linalg.norm(axis)), 1., abs_tol=1e-8)):
            raise ValueError("STEP: eje físico guardado inválido")
    return metadata


def seal_step_copy(source: Path, target: Path) -> dict:
    from app.services.step_cfd_seal import seal_step_copy as prepare
    return prepare(source, target)


def load_step_geometry(source: Path, angles: tuple) -> dict:
    import gmsh
    sealed = step_hinge_metadata(source)
    if len(angles) != 4 or not all(math.isfinite(float(a)) and abs(a) <= 15 for a in angles):
        raise ValueError("STEP: se requieren cuatro deflexiones finitas dentro de ±15°")
    gmsh.option.setString("Geometry.OCCTargetUnit", "M")
    gmsh.model.occ.importShapes(str(source))
    gmsh.model.occ.synchronize()
    solids = gmsh.model.getEntities(3)
    if sealed and len(solids) != 5:
        raise ValueError("STEP cerrado: se requieren un cuerpo fijo y cuatro canards")
    if len(solids) < 5:
        raise ValueError("STEP: faltan el cuerpo y cuatro canards sólidos independientes")
    low_x, low_y, low_z, high_x, high_y, high_z = gmsh.model.getBoundingBox(-1, -1)
    length = high_z-low_z
    if not .1 <= length <= 5 or length <= max(high_x-low_x, high_y-low_y):
        raise ValueError("STEP: se requiere un cohete en unidades CAD con eje longitudinal +Z")
    z_mid = (low_z+high_z)/2
    centers = {tag: gmsh.model.occ.getCenterOfMass(3, tag) for _, tag in solids}
    radial = sorted(centers, key=lambda t: math.hypot(centers[t][0], centers[t][1]), reverse=True)[:4]
    top = min(radial, key=lambda t: centers[t][0])
    bottom = max(radial, key=lambda t: centers[t][0])
    right = max(radial, key=lambda t: centers[t][1])
    left = min(radial, key=lambda t: centers[t][1])
    canards = (top, right, bottom, left)
    if len(set(canards)) != 4:
        raise ValueError("STEP: no se pueden identificar cuatro canards en cuadrantes distintos")
    hinges = []
    masses = {t: gmsh.model.occ.getMass(3, t) for _, t in solids}
    for k, tag in enumerate(canards):
        if sealed:
            physical = sealed["hinges_native_m"][k]
            pivot, axis = np.asarray(physical["pivot_m"]), np.asarray(physical["axis"])
            center_saved = np.asarray(physical["sealed_center_m"])
            if not np.allclose(centers[tag], center_saved, rtol=0, atol=2e-7):
                raise ValueError("STEP cerrado: identidad del canard no coincide con sus metadatos")
            if float(angles[k]):
                gmsh.model.occ.rotate([(3, tag)], *pivot.tolist(), *axis.tolist(), math.radians(float(angles[k])))
            convert = lambda v: [float(v[2]), float(v[1]), float(-v[0])]
            hinges.append({"canard": k+1, "solid_tag": tag,
                           "pivot_m": convert(pivot-np.array((0, 0, z_mid))), "axis": convert(axis),
                           "angle_deg": float(angles[k]), "method": "hash-bound original STEP radial bore"})
            continue
        cylinders = []
        for dim, face in gmsh.model.getBoundary([(3, tag)], oriented=False):
            if gmsh.model.getType(dim, face) != "Cylinder":
                continue
            lo, hi = gmsh.model.getParametrizationBounds(2, face)
            # A full cylindrical bore is unambiguous; partial rounded corners
            # of the root are not hinges and must never win by bounding size.
            if abs(float(hi[0]-lo[0])-2*math.pi) > 1e-5:
                continue
            derivatives = np.asarray(gmsh.model.getDerivative(2, face, ((lo+hi)/2).tolist())).reshape(2, 3)
            axis = derivatives[1]/np.linalg.norm(derivatives[1])
            centre = np.asarray(gmsh.model.occ.getCenterOfMass(2, face))
            radial_axis = np.asarray((centers[tag][0], centers[tag][1], 0.))
            if abs(float(np.dot(axis, radial_axis/np.linalg.norm(radial_axis)))) < .99:
                continue
            if np.dot(axis, radial_axis) < 0:
                axis = -axis
            cylinders.append((face, centre, axis))
        if len(cylinders) != 1:
            raise ValueError(f"STEP: canard C{k+1} sin un único agujero cilíndrico radial de articulación")
        face, pivot, axis = cylinders[0]
        if float(angles[k]):
            gmsh.model.occ.rotate([(3, tag)], *pivot.tolist(), *axis.tolist(), math.radians(float(angles[k])))
        convert = lambda v: [float(v[2]), float(v[1]), float(-v[0])]
        hinges.append({"canard": k+1, "solid_tag": tag, "bore_face": face,
                       "pivot_m": convert(pivot-np.array((0, 0, z_mid))),
                       "axis": convert(axis), "angle_deg": float(angles[k]),
                       "method": "full radial cylinder from STEP B-rep"})
    # Keep the B-rep in its CAD frame. OCC rigid transforms leave degenerate
    # ogive pole vertices stale in this STEP; transform numerical mesh nodes
    # once, at export, instead of changing the supporting CAD surfaces.
    gmsh.model.occ.synchronize()
    for _, tag in solids:
        if not math.isclose(gmsh.model.occ.getMass(3, tag), masses[tag], rel_tol=1e-7, abs_tol=1e-13):
            raise ValueError("STEP: la transformación cambió el volumen de una pieza original")
    return {"body_length_m": length, "components_closed": len(solids), "canards": 4,
            "solids": solids, "canard_tags": list(canards), "hinges": hinges,
            "source_bounds_m": [low_x, high_x, low_y, high_y, low_z, high_z],
            "longitudinal_origin_step_m": z_mid, "radial_origin_step_m": [0., 0.],
            "coordinate_transform": "STEP units -> m; (z-z_mid, y, -x)",
            "apertures_sealed": bool(sealed), "simplified": bool(sealed),
            "modeling_assumption": sealed["modeling_assumption"] if sealed else "original exposed apertures"}


def _is_farfield_face(face: int, bounds: tuple) -> bool:
    import gmsh
    if gmsh.model.getType(2, face) != "Plane":
        return False
    center = np.asarray(gmsh.model.occ.getCenterOfMass(2, face))
    lo, hi = gmsh.model.getParametrizationBounds(2, face)
    normal = np.asarray(gmsh.model.getNormal(face, ((lo+hi)/2).tolist()))
    return any(abs(abs(normal[i])-1) < 1e-8 and
               min(abs(center[i]-bounds[i]), abs(center[i]-bounds[i+3])) < 1e-8 for i in range(3))


def external_air_volume(volumes: list, bounds: tuple) -> int:
    """OCC bounds inherit CAD tolerances; use the six actual box planes."""
    import gmsh
    external = [t for d, t in volumes if d == 3 and
                sum(_is_farfield_face(s, bounds) for _, s in gmsh.model.getBoundary([(3, t)], oriented=False)) == 6]
    if len(external) != 1:
        raise ValueError("STEP: el dominio exterior no tiene un único volumen de aire conectado")
    return external[0]


def _wall_groups(fluid: int | list[int], geom: dict, bounds: tuple) -> dict:
    """Retain boundary identities, including faces split by exact CAD contacts."""
    import gmsh
    originals = {tag: set(s for _, s in gmsh.model.getBoundary([(3, tag)], oriented=False))
                 for tag in geom["canard_tags"]}
    original_bounds = {s: np.array(gmsh.model.getBoundingBox(2, s)) for faces in originals.values() for s in faces}
    groups = {name: [] for name in (*WALLS, "farfield")}
    volumes=[fluid] if isinstance(fluid,int) else fluid
    for _, face in gmsh.model.getBoundary([(3,t) for t in volumes], combined=True, oriented=False):
        if _is_farfield_face(face, bounds):
            groups["farfield"].append(face)
            continue
        owner = None
        for k, tag in enumerate(geom["canard_tags"]):
            if face in originals[tag]:
                owner = k
                break
        if owner is None:
            # Boolean cuts can split a canard at a body intersection. Project
            # the new surface's centre onto its exact underlying CAD surface,
            # then compare with surviving original canard surfaces in its box.
            center = gmsh.model.occ.getCenterOfMass(2, face)
            point, _ = gmsh.model.getClosestPoint(2, face, center)
            point = np.asarray(point)
            owners = []
            for k, tag in enumerate(geom["canard_tags"]):
                candidates = [s for s in originals[tag]
                              if np.all(point >= original_bounds[s][:3]-2e-7)
                              and np.all(point <= original_bounds[s][3:]+2e-7)]
                for candidate in candidates:
                    projected, parameters = gmsh.model.getClosestPoint(2, candidate, point.tolist())
                    if (np.linalg.norm(np.asarray(projected)-point) < 1e-8
                            and gmsh.model.isInside(2, candidate, parameters, parametric=True) == 1):
                        owners.append(k)
                        break
            if len(owners) > 1:
                raise ValueError("STEP: pared compartida por varios canards; revisar intersecciones del CAD")
            owner = owners[0] if owners else None
        groups["rocket" if owner is None else f"canard_{owner+1}"].append(face)
    if not all(groups.values()):
        raise ValueError("STEP: faltan fronteras de cuerpo, cuatro canards o campo lejano")
    return groups


def build_step_mesh(case: Path, audit: dict) -> dict:
    import gmsh
    import pyvista as pv
    from app.services.cfd_geometry import _write_binary_stl
    from app.services.su2_mesh import validate_tetra_quality
    gmsh.initialize()
    try:
        mesh_policy = configure_reproducible_mesher()
        gmsh.model.add("Sultana original STEP")
        geom = load_step_geometry(case / "geometry/source.step", tuple(audit["canard_deg"]))
        audit["geometry"].update({k: v for k, v in geom.items() if k not in ("solids", "canard_tags")})
        (case / "laboratory.json").write_text(json.dumps(audit, indent=2, ensure_ascii=False), encoding="utf-8")
        print("CFD_STEP_GEOMETRY " + json.dumps({k: v for k, v in geom.items() if k not in ("solids", "canard_tags")}), flush=True)
        boxes = np.array([gmsh.model.getBoundingBox(d, t) for d, t in geom["solids"]])
        bb = np.concatenate((boxes[:, :3].min(axis=0), boxes[:, 3:].max(axis=0)))
        padding = diagnostic_domain_padding(geom["body_length_m"], audit)
        lo, hi = bb[:3]-padding, bb[3:]+padding
        outer = gmsh.model.occ.addBox(*lo.tolist(), *(hi-lo).tolist())
        print(f"CFD_STEP cutting supplied CAD air domain; prepared sealed copy={geom['apertures_sealed']}", flush=True)
        volumes, _ = gmsh.model.occ.cut([(3, outer)], geom["solids"], removeTool=False)
        gmsh.model.occ.synchronize()
        fluid = external_air_volume(volumes, tuple(np.concatenate((lo, hi))))
        isolated = [t for d, t in volumes if d == 3 and t != fluid]
        isolated_volume = sum(gmsh.model.occ.getMass(3, t) for t in isolated)
        groups = _wall_groups(fluid, geom, tuple(np.concatenate((lo, hi))))
        gmsh.model.occ.remove([*geom["solids"], *((3, t) for t in isolated)], recursive=True)
        gmsh.model.occ.synchronize()
        for k, (name, faces) in enumerate(groups.items(), 1):
            gmsh.model.addPhysicalGroup(2, faces, tag=k, name=name)
        gmsh.model.addPhysicalGroup(3, [fluid], name="fluid")
        wall_faces = [face for name in WALLS for face in groups[name]]
        distance = gmsh.model.mesh.field.add("Distance")
        gmsh.model.mesh.field.setNumbers(distance, "SurfacesList", wall_faces)
        gmsh.model.mesh.field.setNumber(distance, "Sampling", 50)
        threshold = gmsh.model.mesh.field.add("Threshold")
        for key, value in {"InField": distance, "SizeMin": audit["mesh_size_m"],
                           "SizeMax": audit["farfield_size_m"], "DistMin": .02, "DistMax": .3}.items():
            gmsh.model.mesh.field.setNumber(threshold, key, value)
        refinements=audit.get('mesh_diagnostics',{}).get('refinement_regions',[])
        background,_=add_local_refinement_fields(threshold,refinements,geom['longitudinal_origin_step_m'],
                                                  audit['mesh_size_m'],audit['farfield_size_m'])
        gmsh.model.mesh.field.setAsBackgroundMesh(background)
        gmsh.option.setNumber("Mesh.MeshSizeFromPoints", 0)
        # Imported trimmed B-splines can have singular curvature outside their
        # active patch. Curve constraints retain CAD detail; size comes from
        # the requested distance field, not unbounded curvature refinement.
        gmsh.option.setNumber("Mesh.MeshSizeFromCurvature", 0)
        gmsh.option.setNumber("Mesh.MinimumCirclePoints", 24)
        # Boundary circles alone do not control triangles in the middle of a
        # long cylinder. Bound its analytic circumferential edge size without
        # evaluating the singular curvature of imported B-spline patches.
        from app.services.su2_surface_resolution import cylinder_resolution_limits
        cylinder_sizes = cylinder_resolution_limits(wall_faces,
            chord_error_target_m=audit.get('mesh_diagnostics',{}).get('cylinder_chord_error_target_m'))
        local_sizing = None
        if audit.get('surface_resolution', 'legacy') in ('cad_local_v1','cad_local_v2'):
            from app.services.su2_surface_resolution import identify_resolution_regions
            local_sizing, _ = identify_resolution_regions(groups, geom, audit['mesh_size_m'],
                audit.get('surface_refinement_scale', 1.),
                topological_boundaries=audit['surface_resolution']=='cad_local_v2')
        def size_callback(dim, tag, x, y, z, lc):
            bounded = min(lc, cylinder_sizes.get((dim,tag), lc))
            return local_sizing(dim, tag, x, y, z, bounded) if local_sizing else bounded
        gmsh.model.mesh.setSizeCallback(size_callback)
        gmsh.option.setNumber("Mesh.MeshSizeExtendFromBoundary", 0)
        gmsh.option.setNumber("Mesh.Algorithm3D", 1)
        gmsh.option.setNumber("Mesh.Optimize", 1)
        gmsh.option.setNumber("Mesh.OptimizeNetgen", 1)
        from app.services.su2_surface_audit import save_gmsh_frontier
        print("CFD_STEP generating and retaining tagged surface frontier", flush=True)
        gmsh.model.mesh.generate(2)
        frontier = save_gmsh_frontier(case, groups)
        retry_faces = surface_remesh_faces(frontier, set(face for faces in groups.values() for face in faces))
        if retry_faces:
            topology = cad_topology_evidence([face for faces in groups.values() for face in faces])
            (case/'cad_topology_audit.json').write_text(json.dumps(topology,indent=2),encoding='utf-8')
            if not topology['closed_curve_incidence']:
                raise ValueError('STEP: incidencia de curvas CAD inválida; se detiene sin alterar la topología')
            # Do not change curves, weld nodes or invent missing facets. Re-run
            # the CAD-constrained triangulator only on the implicated surfaces.
            import shutil
            evidence = case / 'surface_initial'; evidence.mkdir()
            for name in ('surface_frontier.npz','surface_frontier.vtp','surface_frontier_audit.json','surface_frontier_extraction.json'):
                if (case/name).is_file(): shutil.copy2(case/name, evidence/name)
            gmsh.model.mesh.clear([(2, face) for face in retry_faces])
            for face in retry_faces: gmsh.model.mesh.setAlgorithm(2, face, 5)
            print('CFD_STEP surface Delaunay retry: ' + json.dumps(retry_faces), flush=True)
            gmsh.model.mesh.generate(2)
            frontier = save_gmsh_frontier(case, groups)
            frontier['remesh'] = dict(algorithm_2d=5, faces=list(retry_faces), attempts=1, original_cad_unchanged=True)
            (case / 'surface_frontier_audit.json').write_text(json.dumps(frontier,indent=2),encoding='utf-8')
        if not frontier["valid"]:
            raise ValueError("STEP: frontera inválida; revisar cruces, degeneraciones o conexiones antes de mallar volumen")
        if audit.get('surface_resolution', 'legacy') in ('cad_local_v1','cad_local_v2') or audit.get('mesh_diagnostics', {}).get('measure_cad_resolution'):
            from app.services.su2_surface_resolution import write_resolution_report
            write_resolution_report(case, groups, geom, audit.get('surface_refinement_scale', 1.))
        print("CFD_STEP generating conforming CAD volume mesh", flush=True)
        gmsh.model.mesh.generate(3)
        types, tags, nodes = gmsh.model.mesh.getElements(3, fluid)
        if list(types) != [4]:
            raise ValueError("STEP: se requieren tetraedros lineales de volumen")
        qualities = gmsh.model.mesh.getElementQualities(tags[0], "minSICN")
        minimum = validate_tetra_quality(qualities)
        cells = np.asarray(nodes[0], dtype=np.int64).reshape(-1, 4)
        if not 0 < len(cells) <= 1_000_000:
            raise ValueError(f"STEP: malla vacía o excede el perfil portátil ({len(cells)} celdas)")
        retained = np.load(case/'surface_frontier.npz',allow_pickle=False)
        old_signature=_frontier_fingerprint(retained['points_m'],retained['triangles'],retained['face_ids'],retained['marker_ids'])
        final_tags,final_xyz,_=gmsh.model.mesh.getNodes()
        final_lookup={int(tag):i for i,tag in enumerate(final_tags)}
        final_triangles,final_faces,final_markers=[],[],[]
        for marker,faces in enumerate(groups.values()):
            for face in faces:
                kinds,_,connections=gmsh.model.mesh.getElements(2,face)
                for kind,connection in zip(kinds,connections):
                    if kind != 2: raise ValueError('STEP: frontera final no triangular')
                    triangles=np.asarray(connection,dtype=np.int64).reshape(-1,3)
                    final_triangles.extend(triangles)
                    final_faces.extend([face]*len(triangles)); final_markers.extend([marker]*len(triangles))
        final_triangles=np.asarray(final_triangles,dtype=np.int64)
        post_volume=verify_volume_frontier(cells,final_triangles)
        final_indices=np.asarray([[final_lookup[int(tag)] for tag in triangle] for triangle in final_triangles])
        final_signature=_frontier_fingerprint(np.asarray(final_xyz).reshape(-1,3),final_indices,final_faces,final_markers)
        post_volume['audited_surface_unchanged']=old_signature == final_signature
        if old_signature != final_signature:
            import shutil
            previous=case/'surface_pre_volume'; previous.mkdir()
            for name in ('surface_frontier.npz','surface_frontier.vtp','surface_frontier_audit.json','surface_frontier_extraction.json'):
                shutil.copy2(case/name,previous/name)
            frontier=save_gmsh_frontier(case,groups)
            if local_sizing:
                from app.services.su2_surface_resolution import write_resolution_report
                write_resolution_report(case, groups, geom, audit.get('surface_refinement_scale', 1.))
        post_volume['surface_valid']=bool(frontier['valid'])
        (case/'volume_frontier_audit.json').write_text(json.dumps(post_volume,indent=2),encoding='utf-8')
        if not post_volume['valid'] or not frontier['valid']:
            raise ValueError('STEP: frontera final no coincide con los tetraedros o perdió su validez')
        gmsh.model.mesh.affineTransform([0, 0, 1, -geom["longitudinal_origin_step_m"],
                                        0, 1, 0, 0, -1, 0, 0, 0, 0, 0, 0, 1])
        node_tags, coordinates, _ = gmsh.model.mesh.getNodes()
        coords = np.asarray(coordinates).reshape(-1, 3)
        node_index = {int(tag): i for i, tag in enumerate(node_tags)}
        indices = np.array([[node_index[int(n)] for n in tet] for tet in cells])
        retained = np.load(case / 'surface_frontier.npz', allow_pickle=False)
        # Frontier coordinates were saved in the original CAD frame; node tags
        # connect those boundary nodes to the final body-axis volume coordinates.
        boundary_tags = retained['node_tags'][retained['triangles']]
        boundary_indices = np.array([[node_index[int(n)] for n in triangle] for triangle in boundary_tags])
        fingerprint = mesh_fingerprint(coords, indices, boundary_indices, retained['marker_ids'])
        preview = pv.UnstructuredGrid(np.column_stack((np.full(len(cells), 4), indices)).ravel(),
                                      np.full(len(cells), pv.CellType.TETRA, dtype=np.uint8), coords)
        preview.cell_data['minSICN'] = qualities
        preview.save(case / "mesh_preview.vtu")
        triangles = []
        for face in wall_faces:
            types2, _, nodes2 = gmsh.model.mesh.getElements(2, face)
            for typ, ns in zip(types2, nodes2):
                if typ != 2:
                    raise ValueError("STEP: pared con elementos no triangulares")
                triangles.extend([[tuple(coords[node_index[int(n)]]) for n in tri]
                                  for tri in np.asarray(ns).reshape(-1, 3)])
        _write_binary_stl(case / "geometry/rocket.stl", b"Original STEP CFD boundary, SI, +X nose", triangles)
        gmsh.write(str(case / "mesh.su2"))
        geom.pop("solids"); geom.pop("canard_tags")
        geom.update(sha256=sha256((case / "geometry/rocket.stl").read_bytes()).hexdigest(),
                    isolated_air_cavities_excluded=len(isolated), isolated_air_volume_m3=isolated_volume)
        audit["geometry"].update(geom)
        (case / "laboratory.json").write_text(json.dumps(audit, indent=2, ensure_ascii=False), encoding="utf-8")
        result = {"valid": True, "cells": len(cells), "nodes": len(node_tags), "min_sicn": minimum,
                  "reproducibility": {**mesh_policy, 'mesh_fingerprint': fingerprint},
                  "diagnostic_refinement_regions": refinements,
                  "post_volume_frontier": post_volume,
                  "quality_floor": 1e-6, "mesher": "Gmsh OpenCASCADE exact STEP subtraction",
                  "wall_markers": list(WALLS), "boundary_faces": {k: len(v) for k, v in groups.items()},
                  "boundary_layers": False, "geometry_simplified": geom["simplified"],
                  "note": ("Authorized closed CFD copy" if geom["apertures_sealed"] else "Original CAD")
                          + "; exploratory mesh, requires convergence and wall-resolution study."}
        (case / "mesh_audit.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
        return result
    finally:
        gmsh.model.mesh.removeSizeCallback()
        gmsh.finalize()
