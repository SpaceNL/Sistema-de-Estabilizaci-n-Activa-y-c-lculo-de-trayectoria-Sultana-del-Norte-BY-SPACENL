"""Numerical frontier diagnostics, independent of either CAD kernel.

Do not heal, merge, move or remove nodes here. Keep original node and CAD-face
identities so a failed volume mesh can be traced back to its actual frontier.
"""
from __future__ import annotations

import json
from fractions import Fraction
from functools import lru_cache
from pathlib import Path
import time

import numpy as np


class _UncertainOrientation(Exception):
    """The floating-point error bound cannot certify a determinant sign."""


def _sub(a, b):
    return tuple(x-y for x, y in zip(a, b))


def _dot(a, b):
    return sum(x*y for x, y in zip(a, b))


def _cross(a, b):
    return (a[1]*b[2]-a[2]*b[1], a[2]*b[0]-a[0]*b[2], a[0]*b[1]-a[1]*b[0])


def _orient_sign(a, b, c, d):
    """Filtered orient3d; uncertain (including coplanar) signs use exact input.

    Do not normalize the normal, divide by small plane distances, or apply a
    geometric epsilon to the narrow phase. The conservative roundoff bound
    covers the determinant's six products; zero/underflow is never certified.
    """
    if any(np.array_equal(d, p) for p in (a, b, c)):
        return 0
    u, v, w = a-d, b-d, c-d
    # Bound every nonzero factor, not just the final determinant/error bound:
    # (1e-200 * 1e-200) * 1e200 loses information before the last product.
    # This envelope keeps pair/triple products AND their error bounds normal.
    if any(x != 0 and (not np.isfinite(x) or abs(x) < 1e-90 or abs(x) > 1e90)
           for vector in (u, v, w) for x in vector):
        raise _UncertainOrientation
    terms = (u[0]*v[1]*w[2], u[1]*v[2]*w[0], u[2]*v[0]*w[1],
             u[2]*v[1]*w[0], u[1]*v[0]*w[2], u[0]*v[2]*w[1])
    det = sum(terms[:3])-sum(terms[3:])
    bound = 32*np.finfo(float).eps*sum(abs(t) for t in terms)
    if not np.isfinite(det) or bound == 0 or abs(det) <= bound:
        raise _UncertainOrientation
    return 1 if det > 0 else -1


@lru_cache(maxsize=65536)
def _exact_point(point):
    return tuple(Fraction(float(x)) for x in point)


def _legal_contact(point, shared):
    if point in shared:
        return True
    if len(shared) != 2:
        return False
    edge, delta = _sub(shared[1], shared[0]), _sub(point, shared[0])
    if any(_cross(edge, delta)):
        return False
    return 0 <= _dot(delta, edge) <= _dot(edge, edge)


def _blend(a, b, fraction):
    return tuple(x+fraction*(y-x) for x, y in zip(a, b))


def _clip_polygon(polygon, triangle, normal):
    """Exact convex clipping, retaining zero-area contacts as well as overlaps."""
    for j in range(3):
        start, end = triangle[j], triangle[(j+1) % 3]
        edge = _sub(end, start)
        clipped = []
        if not polygon:
            break
        for p, q in zip(polygon, polygon[1:]+polygon[:1]):
            ds = _dot(_cross(edge, _sub(p, start)), normal)
            de = _dot(_cross(edge, _sub(q, start)), normal)
            if ds >= 0:
                clipped.append(p)
            if (ds < 0) != (de < 0):
                clipped.append(_blend(p, q, ds/(ds-de)))
        polygon = clipped
    return polygon


def _exact_crosses(a, b, shared_points):
    a, b = [tuple(_exact_point(tuple(p)) for p in t) for t in (a, b)]
    shared = tuple(_exact_point(tuple(p)) for p in shared_points)
    na, nb = [_cross(_sub(t[1], t[0]), _sub(t[2], t[0])) for t in (a, b)]
    da = [_dot(_sub(p, b[0]), nb) for p in a]
    db = [_dot(_sub(p, a[0]), na) for p in b]
    if any(all(d > 0 for d in values) or all(d < 0 for d in values) for values in (da, db)):
        return False
    if not any(da) and not any(db):
        polygon = _clip_polygon(list(a), b, nb)
        # A coincident triangle has positive area even when all vertices are
        # shared. Legal contacts are only a single vertex or a complete edge.
        if len(shared) == 3:
            return bool(polygon)
        return any(not _legal_contact(p, shared) for p in polygon)
    if len(shared) >= 2:
        return False  # Noncoplanar planes intersect precisely at this edge.
    for source, target, normal, distances in ((a, b, nb, da), (b, a, na, db)):
        for i in range(3):
            start, end = source[i], source[(i+1) % 3]
            ds, de = distances[i], distances[(i+1) % 3]
            if ds == de:
                if ds != 0:
                    continue
                contacts = _clip_polygon([start, end], target, normal)
            else:
                fraction = ds/(ds-de)
                if not 0 <= fraction <= 1:
                    continue
                point = _blend(start, end, fraction)
                contacts = _clip_polygon([point], target, normal)
            if any(not _legal_contact(p, shared) for p in contacts):
                return True
    return False


def _crosses(a, b, normal_a, normal_b, shared_points, tolerance):
    try:
        da = [_orient_sign(*b, p) for p in a]
        db = [_orient_sign(*a, p) for p in b]
        for source, signs in ((a, da), (b, db)):
            nonzero = [s for s in signs if s]
            if nonzero and len(set(nonzero)) == 1:
                zeros = [p for p, s in zip(source, signs) if not s]
                if all(any(np.array_equal(p, q) for q in shared_points) for p in zeros):
                    return False  # Separated, or only a legal shared simplex.
        if not any(da) or not any(db):
            raise _UncertainOrientation  # Coplanar: exact area/contact test.
        if len(shared_points) >= 2:
            return False
        for source, target, signs in ((a, b, da), (b, a, db)):
            for i in range(3):
                ds, de = signs[i], signs[(i+1) % 3]
                if ds*de > 0:
                    continue
                if ds == 0 or de == 0:
                    point = source[i] if ds == 0 else source[(i+1) % 3]
                    if ds != de and any(np.array_equal(point, p) for p in shared_points):
                        continue
                    raise _UncertainOrientation
                line = [_orient_sign(source[i], source[(i+1) % 3], target[j], target[(j+1) % 3])
                        for j in range(3)]
                if all(s > 0 for s in line) or all(s < 0 for s in line):
                    return True
                if not all(line):
                    raise _UncertainOrientation
        return False
    except _UncertainOrientation:
        return _exact_crosses(a, b, shared_points)


def vertex_link_defects(triangles) -> list[int]:
    """Closed vertex links form one cycle; open boundaries may have one path.

    Edge incidence alone misses two closed shells touching at one vertex.
    """
    links={}
    for a,b,c in np.asarray(triangles,dtype=np.int64):
        for vertex,left,right in ((a,b,c),(b,c,a),(c,a,b)):
            graph=links.setdefault(int(vertex),{})
            graph.setdefault(int(left),[]).append(int(right))
            graph.setdefault(int(right),[]).append(int(left))
    defects=[]
    for vertex,graph in links.items():
        degrees=[len(neighbors) for neighbors in graph.values()]
        valid_degree=(all(d==2 for d in degrees) or
                      (degrees.count(1)==2 and all(d in (1,2) for d in degrees)))
        visited=set(); pending=[next(iter(graph))]
        while pending:
            node=pending.pop()
            if node in visited: continue
            visited.add(node); pending.extend(graph[node])
        if not valid_degree or len(visited)!=len(graph): defects.append(vertex)
    return sorted(defects)


def audit_surface(points, triangles, face_ids=None, *, intersection_limit=100):
    """Check open/nonmanifold edges, degeneracies and proper triangle crossings.

Intersection evidence is capped, not acceptance: a capped scan is explicitly
incomplete and can never report a valid frontier. A VTK locator keeps the broad
phase local instead of comparing every triangle with every other triangle.
All coordinates must be metres (including a retained original-CAD frame).
"""
    import pyvista as pv
    from vtkmodules.vtkCommonCore import vtkIdList
    from vtkmodules.vtkCommonDataModel import vtkCellTreeLocator

    points = np.asarray(points, dtype=float)
    triangles = np.asarray(triangles, dtype=np.int64)
    if (points.ndim != 2 or points.shape[1] != 3 or not np.isfinite(points).all()
            or triangles.ndim != 2 or triangles.shape[1] != 3 or not len(triangles)
            or triangles.min() < 0 or triangles.max() >= len(points)):
        raise ValueError("Frontera: nodos/triángulos vacíos, no finitos o índices inválidos")
    faces = np.zeros(len(triangles), dtype=np.int64) if face_ids is None else np.asarray(face_ids, dtype=np.int64)
    if faces.shape != (len(triangles),) or intersection_limit < 1:
        raise ValueError("Frontera: identidad de caras o límite de diagnóstico inválido")
    vertices = points[triangles]
    bounds_low, bounds_high = vertices.min(axis=1), vertices.max(axis=1)
    normals = np.cross(vertices[:, 1]-vertices[:, 0], vertices[:, 2]-vertices[:, 0])
    edges = vertices-np.roll(vertices, 1, axis=1)
    edge_squared = (edges*edges).sum(axis=2).max(axis=1)
    degenerate = np.linalg.norm(normals, axis=1) <= np.maximum(1e-24, 1e-12*edge_squared)
    edge_nodes = np.sort(triangles[:, [[0, 1], [1, 2], [2, 0]]].reshape(-1, 2), axis=1)
    unique_edges, inverse, counts = np.unique(edge_nodes, axis=0, return_inverse=True, return_counts=True)
    open_indices = np.flatnonzero(counts == 1)
    open_owner = {int(inverse[index]): int(index // 3) for index in np.flatnonzero(np.isin(inverse, open_indices))}
    surface = pv.PolyData(points, np.column_stack((np.full(len(triangles), 3), triangles)).ravel())
    # A uniform spatial grid degenerates when a 50 mm body sits in a 6 m
    # farfield: tens of thousands of wall triangles occupy one bucket. Use
    # the adaptive cell tree, keeping the broad phase local at both scales.
    locator = vtkCellTreeLocator()
    locator.SetDataSet(surface)
    locator.BuildLocator()
    pairs, complete = [], True
    candidate_count = 0
    candidates = vtkIdList()
    tolerance = 1e-12
    for i, a in enumerate(vertices):
        if degenerate[i]:
            continue
        low, high = bounds_low[i]-tolerance, bounds_high[i]+tolerance
        # CellTreeLocator appends to the caller-owned list. Reusing it without
        # Reset accumulates earlier queries and duplicates intersection evidence.
        candidates.Reset()
        locator.FindCellsWithinBounds(np.column_stack((low, high)).ravel(), candidates)
        candidate_count += candidates.GetNumberOfIds()
        nearby = np.fromiter((candidates.GetId(k) for k in range(candidates.GetNumberOfIds())), dtype=np.int64)
        nearby = nearby[(nearby > i) & ~degenerate[nearby]
                        & np.all(bounds_low[nearby] <= high, axis=1)
                        & np.all(bounds_high[nearby] >= low, axis=1)]
        # Do not reject candidates using normalized floating-point plane
        # distances: the same cancellation can hide a real intersection.
        first_nodes = set(triangles[i].tolist())
        for j in nearby:
            common = list(first_nodes.intersection(triangles[j].tolist()))
            if _crosses(a, vertices[j], normals[i], normals[j], points[common], tolerance):
                pairs.append([int(i), int(j)])
                if len(pairs) >= intersection_limit:
                    complete = False
                    break
        if not complete:
            break
    open_edges, nonmanifold = int(np.count_nonzero(counts == 1)), int(np.count_nonzero(counts > 2))
    vertex_defects=vertex_link_defects(triangles)
    return {
        "valid": not (open_edges or nonmanifold or vertex_defects or degenerate.any() or pairs) and complete,
        "nodes": len(points), "triangles": len(triangles), "coordinate_units": "m",
        "open_edges": open_edges, "nonmanifold_edges": nonmanifold,
        "nonmanifold_vertices": len(vertex_defects), "nonmanifold_vertex_nodes": vertex_defects,
        "open_edge_nodes": unique_edges[open_indices].tolist(),
        "open_edge_triangle_ids": [[open_owner[int(i)]] for i in open_indices],
        "open_edge_face_ids": [[int(faces[open_owner[int(i)]] )] for i in open_indices],
        "open_edge_coordinates_m": points[unique_edges[open_indices]].tolist(),
        "degenerate_triangles": int(degenerate.sum()),
        "degenerate_face_ids": sorted(set(int(x) for x in faces[degenerate])),
        "intersection_pairs": pairs,
        "intersection_face_pairs": [[int(faces[i]), int(faces[j])] for i, j in pairs],
        "intersection_scan_complete": complete,
        "intersection_limit": intersection_limit,
        "broad_phase_candidate_count": candidate_count,
        "method": "VTK adaptive cell-tree; filtered orient3d with exact rational contact/convex-clip fallback; no healing",
    }


def save_gmsh_frontier(case: Path, groups: dict) -> dict:
    """Persist the exact numerical frontier BEFORE volume generation can fail."""
    import gmsh
    import pyvista as pv

    tags, xyz, _ = gmsh.model.mesh.getNodes()
    points = np.asarray(xyz).reshape(-1, 3)
    lookup = {int(tag): i for i, tag in enumerate(tags)}
    triangles, faces, markers = [], [], []
    element_tags, raw_counts = [], {}
    for marker, entities in enumerate(groups.values()):
        for face in entities:
            types, ids, connectivity = gmsh.model.mesh.getElements(2, face)
            raw_counts[face] = sum(len(v) for v in ids)
            for kind, element_ids, nodes in zip(types, ids, connectivity):
                if kind != 2:
                    raise ValueError("Frontera STEP: solo se aceptan triángulos lineales")
                local = np.asarray(nodes).reshape(-1, 3)
                triangles.extend([[lookup[int(node)] for node in tri] for tri in local])
                faces.extend([face]*len(local))
                markers.extend([marker]*len(local))
                element_tags.extend(element_ids)
    triangles = np.asarray(triangles, dtype=np.int64)
    face_ids = np.asarray(faces, dtype=np.int64)
    marker_ids = np.asarray(markers, dtype=np.int64)
    np.savez_compressed(case / "surface_frontier.npz", points_m=points, triangles=triangles,
                        face_ids=face_ids, marker_ids=marker_ids,
                        marker_names=np.asarray(list(groups)), node_tags=tags,
                        element_tags=np.asarray(element_tags,dtype=np.int64))
    extraction = dict(raw_face_triangle_counts={str(k):int(v) for k,v in raw_counts.items()},
        extracted_triangles=len(triangles), raw_triangles=sum(raw_counts.values()),
        unique_extracted_elements=len(set(int(t) for t in element_tags)),
        complete=len(triangles)==sum(raw_counts.values()) and len(set(int(t) for t in element_tags))==len(triangles))
    (case/'surface_frontier_extraction.json').write_text(json.dumps(extraction,indent=2),encoding='utf-8')
    if not extraction['complete']: raise ValueError('STEP: extracción de frontera incompleta o duplicada')
    surface = pv.PolyData(points, np.column_stack((np.full(len(triangles), 3), triangles)).ravel())
    surface.cell_data["cad_face"] = face_ids
    surface.cell_data["marker_id"] = marker_ids
    surface.save(case / "surface_frontier.vtp")
    path = case / "surface_frontier_audit.json"
    path.write_text(json.dumps({"valid": False, "stage": "scanning",
                               "intersection_scan_complete": False}), encoding="utf-8")
    started = time.monotonic()
    result = audit_surface(points, triangles, face_ids)
    # Older/minimal negative reports still reject. Missing optional diagnostics
    # mean unavailable, never a fabricated empty/defect-free boundary.
    edges=result.get('open_edge_nodes'); owners=result.get('open_edge_triangle_ids')
    result['open_edge_gmsh_node_tags'] = (np.asarray(tags)[np.asarray(edges,dtype=np.int64).reshape(-1,2)].tolist()
                                          if edges is not None else None)
    result['open_edge_gmsh_element_tags'] = ([[int(element_tags[i]) for i in row] for row in owners]
                                             if owners is not None else None)
    result['open_edge_markers'] = ([[list(groups)[int(marker_ids[i])] for i in row] for row in owners]
                                   if owners is not None else None)
    result.update(stage="complete", elapsed_s=time.monotonic()-started,
                  coordinate_frame="original CAD frame, SI; not yet body-axis transformed",
                  marker_names=list(groups))
    path.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print("CFD_STEP_SURFACE_AUDIT " + json.dumps(result), flush=True)
    return result
