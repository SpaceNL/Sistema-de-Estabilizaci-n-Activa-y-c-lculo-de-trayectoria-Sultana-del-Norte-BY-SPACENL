"""Bounded CAD-attached resolution and interior-facet error measurements.

These are geometric diagnostics, never substitutes for the complete frontier
audit, wall-spacing study or physical validation. Coordinates are native CAD SI.
"""
from dataclasses import dataclass
import math

import numpy as np


def cylinder_resolution_limits(wall_faces, *, chord_error_target_m=None):
    """CAD cylinder sizing; optional sagitta target is diagnostic, not a bound.

    Gmsh's requested sizes do not certify actual triangle edges or CAD error.
    Measure the generated facets separately. The omitted target preserves the
    historical face-only R*pi/12 policy exactly, including its curve behavior.
    """
    if chord_error_target_m is not None:
        if (isinstance(chord_error_target_m,bool)
                or not isinstance(chord_error_target_m,(int,float))
                or not math.isfinite(chord_error_target_m) or chord_error_target_m<=0):
            raise ValueError('Objetivo de cuerda cilíndrica: distancia SI positiva requerida')
    import gmsh
    limits={}
    for face in wall_faces:
        if gmsh.model.getType(2,face)!='Cylinder':
            continue
        lo,hi=gmsh.model.getParametrizationBounds(2,face)
        derivative=gmsh.model.getDerivative(2,face,((lo+hi)/2).tolist())
        radius=float(np.linalg.norm(derivative[:3]))
        if not math.isfinite(radius) or radius<=0:
            raise ValueError('Radio CAD cilíndrico inválido')
        size=radius*math.pi/12
        entities={(2,int(face))}
        if chord_error_target_m is not None:
            if chord_error_target_m<radius:
                # Chord = 2*sqrt(e*(2R-e)); stable also for small e/R.
                size=min(size,2*math.sqrt(chord_error_target_m*(2*radius-chord_error_target_m)))
            curves={abs(int(c)) for loop in gmsh.model.occ.getCurveLoops(face)[1] for c in loop}
            entities.update((1,c) for c in curves)
            entities.update((0,abs(p)) for c in curves for dim,p in
                gmsh.model.getBoundary([(1,c)],combined=False,oriented=False) if dim==0)
        for entity in entities:
            limits[entity]=min(limits.get(entity,math.inf),size)
    return limits


@dataclass(frozen=True)
class LocalSurfaceSizing:
    diameter_m: float
    base_size_m: float
    scale: float
    ogive_faces: set[int]
    feature_faces: set[int]
    nose_start_z_m: float
    ogive_curves: frozenset[int] | None = None
    ogive_points: frozenset[int] | None = None

    def __call__(self, dim, tag, x, y, z, lc):
        if dim not in (0, 1, 2):
            return lc
        if self.ogive_curves is None:
            boundary = (dim in (0, 1) and z >= self.nose_start_z_m
                        and math.hypot(x, y) <= self.diameter_m*.55)
        else:
            boundary = ((dim == 1 and tag in self.ogive_curves)
                        or (dim == 0 and tag in self.ogive_points))
        if (dim == 2 and tag in self.ogive_faces) or boundary:
            return min(lc, self.base_size_m*self.scale, self.diameter_m/24*self.scale)
        if dim == 2 and tag in self.feature_faces:
            return min(lc, self.base_size_m*.5*self.scale)
        return lc


def identify_resolution_regions(groups, geom, base_size, scale=1., *, topological_boundaries=False):
    """Locate the main tube analytically, not from the fins' bounding diameter."""
    import gmsh
    length = geom['body_length_m']
    cylinders = []
    for face in groups['rocket']:
        if gmsh.model.getType(2, face) != 'Cylinder':
            continue
        box = gmsh.model.getBoundingBox(2, face)
        if box[5]-box[2] < .3*length:
            continue
        lo, hi = gmsh.model.getParametrizationBounds(2, face)
        du = np.asarray(gmsh.model.getDerivative(2, face, ((lo+hi)/2).tolist()))[:3]
        cylinders.append((box[5]-box[2], 2*float(np.linalg.norm(du)), box[5]))
    if not cylinders:
        raise ValueError('Resolución CAD: no se identifica el cilindro longitudinal principal')
    _, diameter, start = max(cylinders)
    # OCC bounding boxes include tolerances. Avoid classifying the tube itself
    # as ogive from its inflated max-Z bound.
    ogive = {f for f in groups['rocket'] if gmsh.model.getBoundingBox(2, f)[5] > start+1e-6}
    if not ogive:
        raise ValueError('Resolución CAD: no se identifica la ogiva superior')
    canards = {f for name, faces in groups.items() if name.startswith('canard_') for f in faces}
    tube_lo = min(gmsh.model.getBoundingBox(2, f)[2] for f in groups['rocket']
                  if gmsh.model.getType(2, f) == 'Cylinder'
                  and gmsh.model.getBoundingBox(2, f)[5]-gmsh.model.getBoundingBox(2, f)[2] > .3*length)
    rear = {f for f in groups['rocket'] if gmsh.model.occ.getCenterOfMass(2, f)[2] < tube_lo+.15*length}
    regions = {'rear': rear-ogive, 'canards': canards, 'ogive': ogive}
    regions['body'] = set(groups['rocket'])-regions['rear']-ogive
    curves = points = None
    if topological_boundaries:
        # The join ring can sit just BELOW the tolerance-inflated tube AABB.
        # Real CAD incidence, not an inflated-Z cutoff, owns its mesh size.
        # A combined boundary cancels a periodic seam appearing twice with
        # opposite orientation. It still needs a size constraint on both uses.
        curves = frozenset(abs(int(c)) for face in ogive
                           for loop in gmsh.model.occ.getCurveLoops(face)[1] for c in loop)
        points = frozenset(abs(p) for curve in curves
                           for dim,p in gmsh.model.getBoundary([(1,curve)],combined=False,oriented=False) if dim==0)
    sizing = LocalSurfaceSizing(diameter, base_size, scale, ogive, canards | rear, start, curves, points)
    return sizing, regions


def measure_cad_facets(points, triangles, face_ids):
    """Sample centroid and three edge midpoints; vertices alone hide chord error."""
    import gmsh
    xyz = np.asarray(points, dtype=float)[np.asarray(triangles, dtype=np.int64)]
    if not len(xyz) or not np.isfinite(xyz).all():
        raise ValueError('Métricas CAD: frontera vacía o no finita')
    normals = np.cross(xyz[:, 1]-xyz[:, 0], xyz[:, 2]-xyz[:, 0])
    twice_area = np.linalg.norm(normals, axis=1)
    if np.any(twice_area <= 0):
        raise ValueError('Métricas CAD: triángulos degenerados')
    normals /= twice_area[:, None]
    samples = np.stack((xyz.mean(axis=1), (xyz[:, 0]+xyz[:, 1])/2,
                        (xyz[:, 1]+xyz[:, 2])/2, (xyz[:, 2]+xyz[:, 0])/2), axis=1)
    errors, angles, unavailable, outside = [], [], 0, 0
    faces = np.asarray(face_ids)
    for face in np.unique(faces):
        selection = faces == face
        query = samples[selection].reshape(-1, 3)
        try:
            projected, uv = gmsh.model.getClosestPoint(2, int(face), query.ravel().tolist())
            projected = np.asarray(projected).reshape(-1, 3)
            cad_normals = np.asarray(gmsh.model.getNormal(int(face), uv)).reshape(-1, 3)
            lengths = np.linalg.norm(cad_normals, axis=1)
            finite = np.isfinite(projected).all(axis=1) & np.isfinite(cad_normals).all(axis=1) & (lengths > 0)
            distances = np.linalg.norm(query-projected, axis=1)
            errors.extend(distances[finite].tolist())
            dots = np.abs(np.einsum('ij,ij->i', np.repeat(normals[selection], 4, axis=0)[finite],
                                   cad_normals[finite]/lengths[finite, None]))
            angles.extend(np.degrees(np.arccos(np.clip(dots, 0, 1))).tolist())
            unavailable += int((~finite).sum())
            outside += len(query)-gmsh.model.isInside(2, int(face), uv, parametric=True)
        except Exception:
            # A singular pole/unsupported projection is missing evidence, not zero error.
            unavailable += len(query)
    edges = np.linalg.norm(xyz-np.roll(xyz, 1, axis=1), axis=2)
    return dict(complete=unavailable == 0 and outside == 0,
                triangles=len(xyz), sample_count=len(errors), unavailable_samples=unavailable,
                outside_trimmed_face_samples=int(outside), area_m2=float(twice_area.sum()/2),
                edge_max_m=float(edges.max()), edge_p95_m=float(np.percentile(edges, 95)),
                aspect_ratio_max=float((edges.max(axis=1)**2/twice_area).max()),
                cad_distance_max_m=max(errors) if errors else None,
                cad_distance_p95_m=float(np.percentile(errors, 95)) if errors else None,
                normal_angle_max_deg=max(angles) if angles else None,
                normal_angle_p95_deg=float(np.percentile(angles, 95)) if angles else None,
                method='centroid + 3 edge midpoints; count-weighted; unoriented normal angles; no CAD edits')


def write_resolution_report(case, groups, geom, scale=1.):
    """Called before numerical affine export while CAD faces still exist."""
    from hashlib import sha256
    import json
    profile = json.loads((case/'laboratory.json').read_text(encoding='utf-8')).get('surface_resolution','legacy')
    sizing, regions = identify_resolution_regions(groups, geom, .02, scale,
                                                  topological_boundaries=profile=='cad_local_v2')
    with np.load(case/'surface_frontier.npz', allow_pickle=False) as frontier:
        points, triangles, faces = (frontier[k] for k in ('points_m', 'triangles', 'face_ids'))
        reports = {}
        for name, tags in regions.items():
            keep = np.isin(faces, list(tags))
            reports[name] = measure_cad_facets(points, triangles[keep], faces[keep]) if keep.any() else None
    report = dict(schema='sultana.cad-resolution', version=1, diagnostic_only=True,
                  source_sha256=sha256((case/'geometry/source.step').read_bytes()).hexdigest(),
                  frontier_sha256=sha256((case/'surface_frontier.npz').read_bytes()).hexdigest(),
                  diameter_m=sizing.diameter_m, regions=reports,
                  surface_profile=profile,
                  boundary_sizing_method=('OCC trimmed curve loops including periodic seams' if profile=='cad_local_v2'
                                          else 'historical coordinate cutoff'),
                  region_face_ids={k: sorted(v) for k, v in regions.items()},
                  physical_validation=False)
    (case/'surface_resolution.json').write_text(json.dumps(report, indent=2, allow_nan=False), encoding='utf-8')
    return report
