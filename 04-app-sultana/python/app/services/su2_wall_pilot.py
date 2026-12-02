"""Mesh-only conforming normal-layer pilot; never a full SU2 volume mesher."""
import math
import numpy as np


def estimate_first_spacing(*, speed_mps, length_m, density, viscosity, friction_coefficient=.005):
    if any(not math.isfinite(v) or v <= 0 for v in
           (speed_mps, length_m, density, viscosity, friction_coefficient)):
        raise ValueError('Estimación de pared: parámetros SI positivos requeridos')
    nu = viscosity/density
    friction_velocity = speed_mps*math.sqrt(friction_coefficient/2)
    return dict(first_height_m=nu/friction_velocity, target_yplus=1., measured_yplus=None,
                reynolds_length=speed_mps*length_m/nu, friction_velocity_mps=friction_velocity,
                friction_coefficient=friction_coefficient,
                note='Engineering starting estimate with explicit Cf assumption/input, not a measured Y+ or acceptance criterion')


def layered_patch(points, triangles, normals, *, first_height_m, layers=6, growth=1.2):
    """Extrude a shared-node patch, then split each prism consistently by node ID.

    Original base nodes are exact; no old tetrahedra are compressed or moved.
    Mixed signed sub-volumes reject twisted prisms before any orientation fix.
    """
    import pyvista as pv
    from app.services.su2_diagnostics import _tetra_sicn
    from app.services.su2_surface_audit import audit_surface
    points, triangles, normals = np.asarray(points), np.asarray(triangles), np.asarray(normals)
    if (points.shape != normals.shape or points.ndim != 2 or points.shape[1] != 3
            or not np.isfinite(points).all() or not np.isfinite(normals).all()
            or not math.isfinite(first_height_m) or first_height_m <= 0
            or type(layers) is not int or not 1 <= layers <= 24
            or not 1 <= growth <= 1.5):
        raise ValueError('Piloto de capas: parámetros inválidos')
    magnitude = np.linalg.norm(normals, axis=1)
    if np.any(magnitude == 0):
        raise ValueError('Piloto de capas: normal indefinida')
    normals = normals/magnitude[:, None]
    heights = np.r_[0., np.cumsum(first_height_m*growth**np.arange(layers))]
    vertices = np.vstack([points+h*normals for h in heights])
    n = len(points)
    cells, twisted = [], 0
    for layer in range(layers):
        for triangle in triangles:
            a, b, c = np.sort(triangle)+layer*n
            A, B, C = a+n, b+n, c+n
            pieces = np.array(((a, b, c, C), (a, b, C, B), (a, A, B, C)))
            xyz = vertices[pieces]
            volume = np.linalg.det(xyz[:, 1:]-xyz[:, :1])/6
            if not (np.all(volume > 0) or np.all(volume < 0)):
                twisted += 1
            elif np.all(volume < 0):
                pieces[:, [0, 1]] = pieces[:, [1, 0]]
            cells.extend(pieces)
    cells = np.asarray(cells, dtype=np.int64)
    grid = pv.UnstructuredGrid(np.column_stack((np.full(len(cells), 4), cells)).ravel(),
                              np.full(len(cells), pv.CellType.TETRA), vertices)
    quality = np.asarray(_tetra_sicn(grid))
    grid.cell_data['minSICN'] = quality
    faces = np.sort(cells[:, [[0,1,2], [0,1,3], [0,2,3], [1,2,3]]].reshape(-1, 3), axis=1)
    unique, count = np.unique(faces, axis=0, return_counts=True)
    frontier = audit_surface(vertices, unique[count == 1])
    valid = bool(not twisted and np.isfinite(quality).all() and np.all(quality >= 1e-6)
                 and np.all(count <= 2) and frontier['valid'] and frontier['intersection_scan_complete'])
    return grid, dict(valid=valid, diagnostic_only=True, full_volume_ready=False,
        physical_validation=False, min_sicn=float(quality.min()), twisted_prisms=twisted,
        layers=layers, first_height_m=first_height_m, growth=growth,
        total_thickness_m=float(heights[-1]), frontier=frontier,
        base_exactly_unchanged=bool(np.array_equal(grid.points[:n], points)),
        note='Patch pilot only; full CAD/other-wall collision checks and conforming outer volume still required')
